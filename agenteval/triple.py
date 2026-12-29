"""Independent, resumable three-provider scoring of frozen first attempts."""

import argparse
import threading
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
import hashlib
import io
import json
import os
import re
import time

import httpx
from . import (
    benchmark,
    diagnostic_runs as api,
    diagnostics,
    judge,
    line_api,
    scoring,
    supplement,
    xlsx,
)
from .store import Store

MODELS = ("deepseek", "kimi", "qwen")
NAMES = dict(deepseek="DeepSeek V4 Pro", kimi="Kimi K3.1 Pro", qwen="Qwen Plus")


def read(path):
    # Windows can deny a concurrent open briefly during the writer's os.replace.
    # Retry only the local read. Never turn an access error into an empty run.
    for attempt in range(5):
        try:
            return json.loads(path.read_text("utf8"))
        except FileNotFoundError:
            return {}
        except PermissionError:
            if attempt == 4:
                raise
            time.sleep(0.01 * 2**attempt)


def write(path, data):
    diagnostics.save(path, data, required=True)


def folder(db, eid):
    if not re.fullmatch("[a-f0-9]{32}", eid) or not db.runs(eid):
        raise ValueError("实验不存在")
    return db.root / "three-judges" / eid


def docx_text(raw, *, changes=None):
    """Bounded static text only, including tables, headers and footnotes."""
    from zipfile import ZipFile
    from defusedxml.ElementTree import fromstring

    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    lines = []
    with ZipFile(io.BytesIO(raw)) as z:
        if (
            len(z.infolist()) > 512
            or sum(v.file_size for v in z.infolist()) > 16 * 1024**2
            or any(n.endswith("vbaProject.bin") for n in z.namelist())
        ):
            raise ValueError("DOCX 超限或含宏")
        for n in z.namelist():
            if not re.fullmatch(
                r"word/(document|header[0-9]+|footer[0-9]+|footnotes|endnotes)\.xml", n
            ):
                continue
            root = fromstring(z.read(n))
            if any(e.tag in (ns + "altChunk", ns + "object") for e in root.iter()):
                raise ValueError("DOCX 包含嵌入对象")
            for number, p in enumerate(root.iter(ns + "p"), 1):
                line = "".join(
                    e.text or ""
                    if e.tag == ns + "t"
                    else " "
                    if e.tag in (ns + "br", ns + "tab")
                    else ""
                    for e in p.iter()
                )
                if line.strip():
                    lines.append(line)
                if changes is not None:
                    for edit in p.iter():
                        if edit.tag not in (ns + "del", ns + "ins"):
                            continue
                        removed = edit.tag == ns + "del"
                        words = "".join(
                            node.text or ""
                            if node.tag in (ns + "t", ns + "delText")
                            else " "
                            if node.tag in (ns + "br", ns + "tab")
                            else ""
                            for node in edit.iter()
                        )
                        if words:
                            changes.append(
                                dict(
                                    part=n,
                                    paragraph=number,
                                    change="deleted" if removed else "inserted",
                                    text=words,
                                )
                            )
            if changes is not None:
                for table_num, table in enumerate(root.iter(ns + "tbl"), 1):
                    for row_num, row in enumerate(table.findall(ns + "tr"), 1):
                        if row.find(ns + "trPr/" + ns + "ins") is not None:
                            changes.append(
                                dict(
                                    part=n,
                                    table=table_num,
                                    row=row_num,
                                    change="inserted-row",
                                    cells=[
                                        "".join(
                                            node.text or ""
                                            for node in cell.iter(ns + "t")
                                        )
                                        for cell in row.findall(ns + "tc")
                                    ],
                                )
                            )
    if changes:
        lines.append(
            "Tracked revision log for the document above. Deleted text is obsolete. "
            "Inserted text is already included in the revised text above. "
            "Paragraph numbers refer to the original XML part."
        )
        lines.extend(json.dumps(c, ensure_ascii=False) for c in changes)
    return "\n".join(lines)


def workbook(raw, *, template=False):
    if template:
        from .template_text import inspect_template, compact

        raw, book, removed = inspect_template(raw)
    else:
        book = xlsx.inspect(raw)
    info = book.summary()
    cached = {}
    if "formula" in book.flags:
        from openpyxl import load_workbook

        wb = load_workbook(
            io.BytesIO(raw), read_only=True, data_only=True, keep_links=False
        )
        try:
            for sheet in wb:
                for row in sheet:
                    for cell in row:
                        if (
                            cell.value is not None
                            and book.cells.get((sheet.title, cell.coordinate), ("",))[0]
                            == "formula"
                        ):
                            cached[sheet.title, cell.coordinate] = cell.value
        finally:
            wb.close()
    info["cached_formulas"] = len(cached)
    lines = [
        "Workbook cells by sheet and address. Formula caches, if present, are unverified."
    ]
    for sheet in book.sheets:
        lines.append("Sheet " + json.dumps(sheet, ensure_ascii=False))
        rows = {}
        for (s, a), (kind, value) in book.cells.items():
            if s != sheet:
                continue
            v = value if kind in ("text", "number", "bool") else {kind: value}
            if (s, a) in cached:
                v["cache"] = cached[s, a]
            rows.setdefault(re.search(r"\d+", a)[0], {})[a] = v
        lines.extend(
            json.dumps(row, ensure_ascii=False, default=str, separators=(",", ":"))
            for row in rows.values()
        )
    body = "\n".join(lines)
    if template:
        info["flags"].append("template-text-only")
        info["empty_style_nodes"] = removed
        body = compact(body)
    return body, info


def freeze(db, r, base):
    rid = r["id"]
    dest = base / rid
    dest.mkdir(exist_ok=True)
    p = dest / "manifest.json"
    task = db.task(rid)
    if p.exists():
        m = read(p)
        if (
            m["checksum"] != r["checksum"]
            or m["task"] != benchmark.digest(task)
            or m["digest"] != benchmark.digest(m["docs"])
        ):
            raise ValueError("冻结材料校验失败")
        return task, m
    # Existing batches, including their representation of DOCX, stay pinned.
    protocols = {read(x).get("triple_protocol") for x in base.glob("*/manifest.json")}
    if len(protocols) > 1:
        raise ValueError("同一实验出现多种判定协议")
    protocol = next(iter(protocols), line_api.TRIPLE_PROTOCOL)
    docs = db.docs(rid)
    excluded = read(dest / "excluded-build.json")
    for name in excluded:
        docs.pop(name, None)
    attachments = {}
    receipt = db.receipt(rid) or {}
    for name in json.loads(r["warnings"]):
        if name in receipt or name in excluded:
            continue
        raw = supplement.read_attachment(db.workspace(rid), name)
        if name.lower().endswith(".xlsx"):
            if (
                task["key"] == "N"
                and read(dest / "template-review.json").get(name)
                == hashlib.sha256(raw).hexdigest()
                and name.rsplit("/", 1)[-1]
                in (
                    "Heartland_Donor_Database_Q4_Reconciled.xlsx",
                    "Volunteer_Orientation_Attendance_Dec16.xlsx",
                )
            ):
                body, info = workbook(raw, template=True)
            else:
                body, info = workbook(raw)
        elif name.lower().endswith(".docx"):
            changes = (
                []
                if protocol == line_api.TRIPLE_PROTOCOL and task["key"] == "W"
                else None
            )
            body = docx_text(raw, changes=changes)
            info = dict(flags=["text-only"])
            if changes:
                info["flags"].append("tracked-text-v1")
                info["tracked_text"] = {
                    kind: sum(c["change"] == kind for c in changes)
                    for kind in ("deleted", "inserted", "inserted-row")
                }
        else:
            body, info = supplement.extract(name, raw), {}
        if name in docs or not body.strip():
            raise ValueError("附件重复或为空")
        docs[name] = body
        attachments[name] = dict(info, sha256=hashlib.sha256(raw).hexdigest())
    if sum(map(len, docs.values())) > judge.text_limit(task, api.config("kimi")):
        from .template_text import rows_view

        for name, info in attachments.items():
            if name.lower().endswith(".xlsx") and "template-text-only" not in info.get(
                "flags", []
            ):
                packed = rows_view(docs[name])
                if len(packed) < len(docs[name]):
                    docs[name] = packed
                    info["representation"] = "positional-v1"
    if not docs or sum(map(len, docs.values())) > min(
        judge.text_limit(task, api.config(k)) for k in MODELS
    ):
        raise ValueError("交付为空或超过全文限制")
    m = dict(
        task=benchmark.digest(task),
        checksum=r["checksum"],
        docs=docs,
        attachments=attachments,
        excluded=excluded,
        digest=benchmark.digest(docs),
    )
    if protocol:
        m["triple_protocol"] = protocol
    write(p, m)
    return task, m


class Pace:
    def __init__(self, interval):
        self.interval = interval
        self.lock = threading.Lock()
        self.next = 0
        self.stopped = threading.Event()

    def wait(self):
        while not self.stopped.is_set():
            with self.lock:
                now = time.monotonic()
                delta = self.next - now
                if delta <= 0:
                    self.next = now + self.interval
                    return True
            self.stopped.wait(delta)
        return False

    def limited(self):
        with self.lock:
            self.next = max(self.next, time.monotonic() + 65)
            self.interval = min(30, max(self.interval * 2, 10))


def evaluate(model, task, m, path, client, pace, workers=1):
    cfg = api.config(model)
    if "triple_protocol" in m:
        if m["triple_protocol"] != line_api.TRIPLE_PROTOCOL:
            raise ValueError("未知三方判定协议")
        cfg = dict(cfg, triple_protocol=m["triple_protocol"])
    if not cfg["ready"]:
        raise ValueError("密钥未就绪")
    stamp = benchmark.digest([m["task"], m["digest"], cfg, scoring.VERSION])
    data = read(path) or dict(stamp=stamp, config=cfg, rows={}, history={})
    if stamp != data["stamp"]:
        raise ValueError("材料或配置变化")
    pending = [
        (g, i)
        for g in task["groups"]
        for i in g["items"]
        if data["rows"].get(i["id"], {}).get("decision") in (None, "ERROR")
    ]
    if not pending:
        return data
    guard = threading.Lock()
    data["current"] = []

    def one(pair):
        group, item = pair
        k = item["id"]
        for attempt in range(3):
            if not pace.wait():
                return
            with guard:
                data["last_start"] = time.time()
                data["current"].append(k)
                write(path, data)
            req = dict(task=task, group=group, item=item, docs=m["docs"])
            v = api.request(model, cfg, dict(request=req), client)
            with guard:
                prev = data["rows"].get(k)
                if prev:
                    data["history"].setdefault(k, []).append(prev)
                data["rows"][k] = v
                data["current"].remove(k)
                data["summary"] = scoring.summary(
                    task, {i: w["decision"] for i, w in data["rows"].items()}
                )
                write(path, data)
            if v["decision"] != "ERROR":
                return
            last = (v.get("attempts") or [""])[-1]
            if last in ("HTTP 401", "HTTP 402", "HTTP 403", "HTTP 404") or (
                attempt == 2 and last == "HTTP 429"
            ):
                pace.stopped.set()
                raise RuntimeError(v.get("reason", "调用异常"))
            if last == "HTTP 429":
                pace.limited()
            elif last in (
                "RemoteProtocolError",
                "ReadTimeout",
                "ConnectTimeout",
                "ConnectError",
                "HTTP 502",
                "HTTP 503",
            ):
                if attempt < 2:
                    time.sleep(15)
            else:
                return

    # Let the provider see the shared file prefix before parallel requests.
    # Use a real pending criterion, never an extra paid warm-up request.
    if "triple_protocol" in m and workers > 1 and not data["rows"]:
        one(pending.pop(0))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(one, pending))
    return data


@contextmanager
def exclusive(file):
    with file.open("a+b") as lock:
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(
                lock.fileno(),
                msvcrt.LK_LOCK if file.name == "snapshot.lock" else msvcrt.LK_NBLCK,
                1,
            )
        else:
            import fcntl

            fcntl.flock(
                lock,
                fcntl.LOCK_EX
                if file.name == "snapshot.lock"
                else fcntl.LOCK_EX | fcntl.LOCK_NB,
            )
        yield


def selected_runs(db, eid, run_ids=None):
    runs = db.runs(eid)
    if run_ids is None:
        return runs
    chosen = set(run_ids)
    selected = [r for r in runs if r["id"] in chosen]
    if not chosen or len(selected) != len(chosen) or len(chosen) != len(run_ids):
        raise ValueError("运行编号为空、重复或不属于本实验")
    if any(r["state"] != "succeeded" for r in selected):
        raise ValueError("定向续评仅接受成功交付的运行编号")
    return selected


def preview(db, eid, run_ids=None):
    base = folder(db, eid)
    result = []
    for r in selected_runs(db, eid, run_ids):
        if r["state"] != "succeeded":
            continue
        rid = r["id"]
        dest = base / rid
        m = read(dest / "manifest.json")
        criteria = scoring.criteria(db.task(rid))
        models = {}
        for model in MODELS:
            state = read(dest / (model + ".json"))
            rows = state.get("rows", {})
            models[model] = dict(
                unrequested=len(set(criteria) - set(rows)),
                retry=sum(x["decision"] == "ERROR" for x in rows.values()),
                inflight=state.get("current") or [],
            )
        result.append(
            dict(
                id=rid,
                task=r["task"],
                agent=r["agent"],
                attempt=r["attempt"],
                frozen=bool(m),
                chars=sum(map(len, m.get("docs", {}).values())),
                models=models,
            )
        )
    return result


def run_model(db, eid, model, run_ids=None):
    if model not in MODELS:
        raise ValueError("未知模型")
    base = folder(db, eid)
    base.mkdir(parents=True, exist_ok=True)
    with exclusive(base / (model + ".lock")), httpx.Client() as client:
        done = set()
        status = base / (model + ".json")
        blocked = {}
        if run_ids is not None:
            selected_runs(db, eid, run_ids)
            # Preserve warnings outside the requested scope.
            blocked = {
                rid: reason
                for rid, reason in read(status).get("blocked", {}).items()
                if rid not in run_ids
            }
        pace = Pace({"kimi": 4, "deepseek": 1, "qwen": 1.5}[model])
        workers = {"kimi": 2, "deepseek": 5, "qwen": 3}[model]
        while True:
            runs = selected_runs(db, eid, run_ids)
            for r in runs:
                rid = r["id"]
                if rid in done or r["state"] != "succeeded":
                    continue
                existing = read(base / rid / (model + ".json"))
                if existing.get("current"):
                    blocked[rid] = "有未确认的请求，请先核对响应归档和运行状态"
                    done.add(rid)
                    continue
                write(status, dict(state="running", rid=rid, blocked=blocked))
                try:
                    with exclusive(base / "snapshot.lock"):
                        task, m = freeze(db, r, base)
                except (OSError, ValueError, KeyError, ImportError) as exc:
                    blocked[rid] = type(exc).__name__ + " " + str(exc)[:135]
                    done.add(rid)
                    if (base / rid).is_dir():
                        write(base / rid / "blocked.json", dict(error=blocked[rid]))
                    continue
                try:
                    data = evaluate(
                        model,
                        task,
                        m,
                        base / rid / (model + ".json"),
                        client,
                        pace,
                        workers,
                    )
                    if any(v["decision"] == "ERROR" for v in data["rows"].values()):
                        blocked[rid] = "存在未通过校验或接口异常的条目"
                    done.add(rid)
                except Exception as exc:
                    problem = (
                        type(exc).__name__
                        + " "
                        + (
                            str(exc)[:150]
                            if isinstance(exc, (ValueError, RuntimeError))
                            else ""
                        )
                    )
                    write(
                        status,
                        dict(state="paused", rid=rid, problem=problem, blocked=blocked),
                    )
                    return
            if not any(r["state"] in ("queued", "running", "awaiting") for r in runs):
                break
            write(status, dict(state="waiting", blocked=blocked))
            time.sleep(12)
        write(
            status,
            dict(
                state="paused" if blocked else "finished",
                completed=len(done),
                blocked=blocked,
            ),
        )


def run(db, eid, run_ids=None):
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(lambda model: run_model(db, eid, model, run_ids), MODELS))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("experiment")
    parser.add_argument(
        "--run-id", action="append", help="限制到所选已成功交付，可重复"
    )
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--run", action="store_true")
    action.add_argument("--preview", action="store_true")
    args = parser.parse_args()
    db = Store()
    if args.preview:
        print(
            json.dumps(
                preview(db, args.experiment, args.run_id), ensure_ascii=False, indent=2
            )
        )
    else:
        run(db, args.experiment, args.run_id)
