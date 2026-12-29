"""Task research view. Read snapshots, never initialise a Store or contact a provider."""

import base64
import csv
import hashlib
import json
import re
import sqlite3
from collections import defaultdict
from contextlib import closing
from pathlib import Path
from . import benchmark as b, scoring, artifacts, supplement, store
from .reading import CACHE, ROOT, translate, glossary, fields

HERE = Path(__file__).parent
CONTENT = HERE / "content"
WEB = HERE / "web"
MODELS = {"deepseek": "DeepSeek", "kimi": "Kimi", "qwen": "Qwen"}
VALID = ("PASS", "FAIL")
HEADER = re.compile(
    r"^(?:ID|Item|Ref|Unit|Parameter|Calculation|Description|Quantity|Value|"
    r"Amount|Total|Date|Source|Student|Name|Email|Status|Notes?|Comments?|"
    r"Donor|Vendor|SKU|Price|Cost|Account|Balance|Weight|Risk|"
    r"Variance|Difference|Result|Factor|Priority|Action|Evidence|Basis)\b",
    re.I,
)


def read(path):
    return json.loads(path.read_text("utf-8-sig")) if path.is_file() else {}


def metadata():
    result = {}
    for name in ["study_cn", "study_main_cn"]:
        for block in (CONTENT / (name + ".txt")).read_text("utf8").strip().split("\n\n"):
            header, body = block.split("\n", 1)
            k, role, brief, goal, names = header.split("|")
            result[k] = dict(
                role=role, brief=brief, goal=goal, names=names.split("、"), cn=body
            )
    return result


def criteria_notes():
    return dict(
        line.split(" ", 1)
        for line in (CONTENT / "study_criteria.txt").read_text("utf8").splitlines()
        if line
    )


def label(v):
    return {"gpt-6.1-terra": "Terra", "gpt-6.3-astra": "Astra"}.get(v, v or "本地规则")


def source_text(doc, zh, manual=None, filename=""):
    lines = doc.splitlines()
    cn = []
    sheets = {}
    headers = {}
    for j, line in enumerate(lines, 1):
        if filename.endswith(".xlsx") and (
            line.startswith('Sheet "') or line.startswith("【工作表】")
        ):
            sheets[j] = translate(line, zh)
            headers = {}
        cells = fields(line) if filename.endswith(".xlsx") else {}
        is_header = (
            cells
            and len(cells) >= 3
            and all(isinstance(x, str) for x in cells.values())
            and max(map(len, cells.values())) <= 70
            and sum(bool(HEADER.match(x)) for x in cells.values()) >= 2
        )
        if is_header:
            headers = {
                k.rstrip("0123456789"): translate(v.replace("\n", " "), zh)
                for k, v in cells.items()
            }
        if manual and j in manual:
            labels = [
                f"{addr} {headers[col]}"
                for addr in cells
                if (col := addr.rstrip("0123456789")) in headers
                and not isinstance(cells[addr], str)
            ]
            cn.append(
                manual[j] + ("\n按表头识别　" + "　｜　".join(labels) if labels else "")
            )
        elif is_header:
            cn.append(
                "　｜　".join(k + " " + headers[k.rstrip("0123456789")] for k in cells)
            )
        elif filename in ("studentAssessment.csv", "studentRegistration.csv") and j > 1:
            cn.append(line.replace('","', " ｜ ").strip('"'))
        elif filename.startswith("tab20_cd11820") and j > 1:
            cn.append(
                line.replace("Congressional District", "国会选区").replace(
                    "ZCTA5", "邮编统计区"
                )
            )
        elif filename.lower().endswith(".csv"):
            cn.append(
                " ｜ ".join(
                    translate(x, zh)
                    for x in next(
                        csv.reader(
                            [line],
                            delimiter=";" if filename == "student-por.csv" else ",",
                        ),
                        [],
                    )
                )
            )
        elif cells and headers:
            cn.append(
                "\n".join(
                    k
                    + " "
                    + headers.get(k.rstrip("0123456789"), "")
                    + "　"
                    + (
                        translate(v, zh)
                        if isinstance(v, str)
                        else (
                            str(v)
                            if not isinstance(v, dict)
                            else str(v.get("formula", ""))
                            + ("　保存值 " + str(v["cache"]) if "cache" in v else "")
                        )
                    )
                    for k, v in cells.items()
                )
            )
        else:
            cn.append(translate(line, zh))
    return dict(lines=lines, cn=cn, manual=list(manual or {}), sheets=sheets)


def decision(v, zh, docs=None):
    result = {
        k: v[k]
        for k in (
            "decision",
            "reason",
            "route",
            "suggestion",
            "basis",
            "citation_issues",
            "machine",
            "reviews",
            "replacement",
            "attempts",
        )
        if k in v
    }
    why = v.get("reason", "") or ""
    result["cn"] = why if re.search("[一-龥]", why) else translate(why, zh)
    result["evidence"] = []
    for e in v.get("evidence") or []:
        f = e["file"]
        lo = e.get("line_start", 0)
        hi = e.get("line_end", lo)
        quote = e.get("quote", "")
        doc = (docs or {}).get(f)
        linked = bool(
            doc
            and lo
            and 0 < lo <= hi <= len(doc["lines"])
            and quote
            and quote in "\n".join(doc["lines"][lo - 1 : hi])
        )
        cn = (
            "\n".join(doc["cn"][lo - 1 : hi])
            if linked
            else "\n".join(translate(t, zh) for t in quote.splitlines())
        )
        sheet = (
            next((v for i, v in reversed(doc.get("sheets", {}).items()) if i <= lo), "")
            if linked
            else ""
        )
        result["evidence"].append(
            dict(file=f, lo=lo, hi=hi, quote=quote, cn=cn, linked=linked, sheet=sheet)
        )
    return result


def blob(raw):
    return base64.b64encode(raw).decode("ascii")


def sources(task, meta, zh):
    extra = {
        "wsdot-24z011.pdf": "华盛顿州交通厅合同投标汇总",
        "sd-rebar.pdf": "钢筋单位重量表",
        "lbnl-alt.pdf": "美国数据中心能耗报告",
        "f1040sc--2024.pdf": "美国国税局附表 C",
    }
    names = dict(zip(task["files"], meta["names"], strict=True))
    docs = {}
    for name in [*names, *task.get("mirrors", {})]:
        try:
            raw = (
                b.material(name)
                if name in names
                else b.mirror(name, task["mirrors"][name])
            )
            sha = hashlib.sha256(raw).hexdigest()
            if name in names and sha != task["hashes"][name]:
                raise ValueError()
            text, note = read(CACHE / (sha + ".json")) or (
                "",
                "未生成可读文本，请下载原件核对。",
            )
            if name.startswith("student") and name.endswith(".csv"):
                text = text.replace("\r\r\n", "\n")
            docs[name] = dict(
                source_text(text, zh, filename=name),
                raw=blob(raw),
                note=note,
                title=names.get(name, extra.get(name, "补充资料")),
            )
        except (OSError, ValueError):
            docs[name] = dict(
                lines=[],
                cn=[],
                title=names.get(name, extra.get(name, "补充资料")),
                note=("补充资料缺失或校验失败。可在项目目录运行 python -m scripts.prepare --references。"
                      if name in extra else "原件缺失或校验失败。"),
            )
    return docs


def delivery(root, r, m, receipt, zh, manual):
    rid = r["id"]
    docs = {}
    if m:
        if (
            m["checksum"] != r["checksum"]
            or m["digest"] != b.digest(m["docs"])
            or m["task"] != b.digest(json.loads(r["snapshot"]))
        ):
            raise ValueError("冻结交付与运行不匹配")
        texts = m["docs"]
    else:
        texts = (
            artifacts.thaw(root / "archive" / rid, r["checksum"])
            if r["checksum"]
            else {}
        )
        texts.update(
            {
                n: x["text"]
                for n, x in receipt.items()
                if x["method"] != "excluded-build"
            }
        )
    for j, (name, text) in enumerate(texts.items()):
        mapped = {
            int(k.split(".")[1]): v
            for k, v in manual.items()
            if k.startswith(str(j) + ".")
        }
        doc = source_text(text, zh, mapped, name)
        info = m.get("attachments", {}).get(name, receipt.get(name, {}))
        doc["note"] = ""
        try:
            raw = (
                text.encode()
                if name == "final.txt"
                else supplement.read_attachment(root / "jobs" / rid / "workspace", name)
            )
            if info.get("sha256"):
                if hashlib.sha256(raw).hexdigest() != info["sha256"]:
                    raise ValueError()
            elif raw.decode("utf-8-sig").replace("\r\n", "\n") != text.replace(
                "\r\n", "\n"
            ):
                raise ValueError()
            doc["raw"] = blob(raw)
        except (OSError, ValueError, KeyError):
            doc["note"] = "原件缺失或与快照不一致，仅提供归档文本。"
        if name.lower().endswith((".pdf", ".docx", ".xlsx", ".html")):
            doc["note"] += " 下方为送评时的文本提取，图形、批注、修订与版式请对照原件。"
        docs[name] = doc
    return docs


def assess(task, rows, model, kind, version, zh, docs, detail, **extra):
    choices = {k: v.get("decision") for k, v in rows.items()}
    summary = scoring.summary(task, choices)
    if extra.get("state", "finished") != "finished":
        summary["score"] = None
    return dict(
        name=model,
        kind=kind,
        version=version,
        summary=summary,
        rows={
            k: (
                decision(v, zh, docs)
                if detail
                else {"decision": v.get("decision"), "route": v.get("route")}
            )
            for k, v in rows.items()
        },
        **extra,
    )


def archived_report(record, task, manifest, source, supplement_data):
    """Show the saved report only for matching frozen inputs and judgments."""
    if (
        not record
        or not manifest
        or (
            record["rubric"] != task["rubric_hash"]
            or record["document_hash"] != manifest["digest"]
            or record["config"] != source["config"]
        )
    ):
        return None
    original, final, changes = source["rows"], record["rows"], record["overrides"]
    errors = {k for k, v in original.items() if v["decision"] == "ERROR"}
    if (
        set(changes) != errors
        or set(final) != set(original)
        or set(final) != set(scoring.criteria(task))
    ):
        return None
    for k, row in final.items():
        if row["decision"] not in VALID:
            return None
        if k in errors:
            if (
                changes[k]["original"] != original[k]
                or changes[k]["config"] != supplement_data.get("config")
                or row != supplement_data.get("rows", {}).get(k)
            ):
                return None
        elif row != original[k]:
            return None
    score = record["summary"]["score"]
    if (
        score
        != scoring.summary(task, {k: v["decision"] for k, v in final.items()})["score"]
    ):
        return None
    return dict(score=score, changes={k: final[k]["decision"] for k in changes})


def nine_rows(nine, batch):
    """Only expose the fully replayed batch for this frozen snapshot."""
    expected = {
        x["agent"] + "-" + x["id"] for x in nine.get("items", []) if x["new"] == "ERROR"
    }
    rows = batch.get("rows", {})
    if (
        len(expected) != 41
        or batch.get("source") != b.digest(nine)
        or set(rows) != expected
        or any(v.get("decision") not in VALID for v in rows.values())
        or b.digest(batch)
        != "62a56c67e6b1d5eac0752eed61752bf5ee2caeced524d958db34f9a1e0355bfd"
    ):
        return {}
    return rows


def nine_report(task, agent, rows, batch):
    if set(rows) != set(scoring.criteria(task)):
        return None, {}
    values = {k: v["decision"] for k, v in rows.items()}
    sub = {k: batch.get(agent + "-" + k, {}) for k, v in values.items() if v == "ERROR"}
    changes = {k: v.get("decision") for k, v in sub.items()}
    final = {**values, **changes}
    if any(v not in VALID for v in final.values()):
        return None, {}
    return dict(score=scoring.summary(task, final)["score"], changes=changes), sub


def completed_scores(task, scores, report):
    """Project a separate view, retaining each original error for inspection."""
    if not report or not report["changes"]:
        return scores
    extra = next(s for s in scores if s["version"].startswith("extra-"))
    original = next(s for s in scores if s["name"] == "Qwen" and s is not extra)
    rows = dict(original["rows"])
    if set(extra["rows"]) != set(report["changes"]):
        raise ValueError("补评范围不匹配")
    for k, decision_value in report["changes"].items():
        row = extra["rows"][k]
        if rows[k]["decision"] != "ERROR" or row["decision"] != decision_value:
            raise ValueError("补评判定不匹配")
        rows[k] = dict(row, prior=rows[k])
    summary = scoring.summary(task, {k: v["decision"] for k, v in rows.items()})
    if summary["score"] != report["score"]:
        raise ValueError("补评汇总不匹配")
    return [
        dict(s, rows=rows, summary=summary) if s is original else s
        for s in scores
        if s is not extra
    ]


def read_runs(con, root, tasks, selected, zh, original=False):
    result = defaultdict(list)
    nine = read(CACHE / "nine.json")
    batch = nine_rows(nine, read(root / "qwen-nine-supplement-v2/results.json"))
    old = {(x["task"], x["agent"]): x for x in nine.get("scores", [])}
    reports = {
        (x["task"], x["agent"], x["experiment"], x["id"]): x
        for x in read(CACHE / "qwen_complete.json")
    }
    supplement_data = read(root / "qwen-supplement-v2/results.json")
    manual = read(ROOT / "scripts/main_review_zh.json").get("texts", {})
    for r in con.execute(
        "select r.*,e.name as batch from run r join experiment e on e.id=r.exp where r.mode!='demo' order by e.created desc,r.attempt desc"
    ):
        k = r["task"]
        if k not in tasks or (selected and k != selected):
            continue
        detail = k == selected
        rid = r["id"]
        ag = r["agent"]
        task = json.loads(r["snapshot"])
        current = tasks[k]
        folder = root / "three-judges" / r["exp"] / rid
        manifest = read(folder / "manifest.json")
        scores = []
        report = None
        formal = []
        rec = con.execute("select * from supplement where run=?", (rid,)).fetchone()
        receipt = json.loads(rec["payload"]) if rec else {}
        if rec and b.digest([rid, rec["first_score"], receipt]) != rec["checksum"]:
            raise ValueError("补收校验失败")
        docs = (
            delivery(
                root,
                r,
                manifest,
                receipt,
                zh,
                manual.get(k + ag[0], {}) if manifest else {},
            )
            if detail
            else {}
        )
        for a in con.execute(
            "select * from assessment where run=? order by created desc,rowid desc",
            (rid,),
        ):
            cfg = json.loads(a["config"])
            rows = {
                v["key"]: json.loads(v["body"])
                for v in con.execute("select * from decision where score=?", (a["id"],))
            }
            for v in con.execute(
                "select * from review where score=? order by revision", (a["id"],)
            ):
                row = rows[v["key"]]
                row.setdefault("reviews", []).append(dict(v))
                row["decision"] = v["decision"]
            formal.append(
                assess(
                    task,
                    rows,
                    label(cfg.get("model")),
                    "正式记录",
                    a["id"],
                    zh,
                    docs,
                    detail,
                    engine=a["engine"],
                    state=a["state"],
                    created=a["created"],
                )
            )
        match = old.get((k, ag), {})
        if match.get("run") == rid:
            rows = {
                x["id"]: dict(
                    decision=x["new"],
                    reason=x["new_reason"],
                    attempts=x.get("attempts", []),
                    evidence=x["new_proof"],
                    route="Rule" if x["rule"] else "Judge",
                )
                for x in nine["items"]
                if (x["task"], x["agent"]) == (k, ag)
            }
            scores.append(
                assess(
                    task,
                    rows,
                    "Qwen",
                    "九题复评 · 含沿用规则",
                    "nine-" + match["version"],
                    zh,
                    docs,
                    detail,
                )
            )
            report, sub = nine_report(task, ag, rows, batch)
            if sub:
                scores.append(
                    assess(
                        task,
                        sub,
                        "Qwen",
                        "单独补评 · 不填回原轮",
                        "extra-" + rid,
                        zh,
                        docs,
                        detail,
                    )
                )
        for key, model in MODELS.items():
            v = read(folder / (key + ".json"))
            if not v:
                continue
            if not manifest or v["stamp"] != b.digest(
                [manifest["task"], manifest["digest"], v["config"], scoring.VERSION]
            ):
                raise ValueError("三方评分与任务不匹配")
            rows = v["rows"]
            scores.append(
                assess(
                    task,
                    rows,
                    model,
                    "三方实验",
                    v["stamp"],
                    zh,
                    docs,
                    detail,
                    protocol=v["config"].get("triple_protocol", "v1"),
                )
            )
            if key == "qwen":
                report = archived_report(
                    reports.get((k, ag, r["exp"], rid)),
                    task,
                    manifest,
                    v,
                    supplement_data,
                )
            if key == "qwen" and any(x["decision"] == "ERROR" for x in rows.values()):
                from scripts.qwen_supplement import EXPECTED

                extra = supplement_data.get("rows", {})
                sub = {
                    q: extra[q]
                    for q in EXPECTED.get(k + ag[0], [])
                    if q in extra and rows.get(q, {}).get("decision") == "ERROR"
                }
                if sub:
                    scores.append(
                        assess(
                            task,
                            sub,
                            model,
                            "单独补评 · 不填回原轮",
                            "extra-" + rid,
                            zh,
                            docs,
                            detail,
                        )
                    )
        skipped = set(manifest.get("excluded", {})) | set(receipt)
        warnings = [
            n
            for n in json.loads(r["warnings"])
            if n not in manifest.get("docs", {}) and n not in skipped
        ]
        run = {
            a: r[a]
            for a in (
                "id",
                "agent",
                "state",
                "batch",
                "started",
                "ended",
                "attempt",
                "error",
                "model",
                "exp",
            )
        }
        count = (
            len(manifest.get("docs", {}))
            if manifest
            else len(read(root / "archive" / rid / "manifest.json"))
            + sum(x["method"] != "excluded-build" for x in receipt.values())
        )
        run.update(
            qwenReport=report,
            scores=scores if original else completed_scores(task, scores, report),
            formal=formal,
            docs=docs,
            warnings=warnings,
            count=count,
            excluded=len(
                skipped - set(manifest.get("docs", {})) - set(docs)
                if manifest
                else [n for n, v in receipt.items() if v["method"] == "excluded-build"]
            ),
            same=task["rubric_hash"] == current["rubric_hash"],
            oldGroups=(
                task["groups"]
                if detail and task["rubric_hash"] != current["rubric_hash"]
                else []
            ),
        )
        result[k, ag].append(run)
    return result


def primary(run):
    if not run or not run["same"]:
        return []
    top = run["formal"][:1]
    return top + [s for s in run["scores"] if not s["version"].startswith("extra-")]


def flags(items, runs):
    indexed = []
    for run in runs:
        indexed.append(
            {(s["name"], s["kind"], s.get("engine")): s for s in primary(run)}
        )

    def verdict(s, key):
        r = s["rows"].get(key, {})
        return r.get("decision") if r.get("route") != "Rule" else None

    out = {}
    for key in items:
        diff = any(
            len({verdict(s, key) for s in v.values()} & set(VALID)) > 1 for v in indexed
        )
        between = any(
            {v[x]["rows"].get(key, {}).get("decision") for v in indexed} == set(VALID)
            for x in indexed[0].keys() & indexed[1].keys()
        )
        fail = any(
            s["rows"].get(key, {}).get("decision") == "FAIL"
            for v in indexed
            for s in v.values()
        )
        out[key] = dict(diff=diff, between=between, fail=fail)
    return out


def build(selected="", root=None, *, original=False):
    from .study_cases import diagnostics, brief, early_stats, double_stats

    root = root or store.home()
    tasks = b.catalog()
    meta = metadata()
    cn = {
        r[0]: r.split("|")[1:]
        for r in (CONTENT / "study_groups.txt").read_text("utf8").splitlines()
        if r
    }
    path = CACHE / "zh.jsonl"
    zh = glossary(path.stat().st_mtime_ns if path.exists() else 0) if selected else {}
    runs = defaultdict(list)
    db = root / "eval.sqlite3"
    if db.exists():
        with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as con:
            con.row_factory = sqlite3.Row
            runs = read_runs(con, root, tasks, selected, zh, original)
    info = {}
    cases = diagnostics(selected, zh, info=info) if root == ROOT / "data/local" else []
    five = [c for c in cases if c["kind"] == "五维"]
    data = dict(
        original=original,
        tasks={},
        selected=selected,
        stats=brief(five),
        earlyStats=early_stats(cases),
        cases=cases,
        **info,
        **double_stats(cases, selected),
    )
    for k, t in tasks.items():
        if selected and k != selected:
            continue
        info = dict(
            meta[k],
            key=k,
            title=t["title"],
            level=t["split"].title(),
            n=len(scoring.criteria(t)),
            ng=len(t["groups"]),
        )
        history = [runs[k, a] for a in ("codex", "dsh")]
        default = [
            next(
                (x for x in side if x["state"] == "succeeded"),
                side[0] if side else None,
            )
            for side in history
        ]
        info["flags"] = flags(scoring.criteria(t), default)
        info["priorities"] = [
            dict(id=x, zh=scoring.criteria(t)[x]["zh"])
            for x, y in info["flags"].items()
            if y["diff"] or y["between"]
        ][:3]
        info["default"] = [
            side.index(r) if r else 0 for side, r in zip(history, default)
        ]
        info["runs"] = [
            (
                dict(
                    id=r["id"],
                    qwenReport=r["qwenReport"] if r["same"] else None,
                    count=r["count"],
                    state=r["state"],
                    scores=[
                        dict(
                            name=s["name"],
                            kind=s["kind"],
                            errors=[
                                k
                                for k, v in s["rows"].items()
                                if v.get("decision") == "ERROR"
                            ],
                            done=s["summary"]["done"],
                            score=s["summary"]["score"],
                            passed=s["summary"]["passed"],
                        )
                        for s in primary(r)
                    ],
                )
                if r
                else None
            )
            for r in default
        ]
        data["tasks"][k] = info
        if selected:
            data["history"] = history
            data["prompt"] = t["prompt"]
            data["sources"] = sources(dict(t, mirrors=b.reference_manifest(t)), meta[k], zh)
            notes = criteria_notes()
            data["groups"] = [
                dict(
                    g,
                    cn=name,
                    items=[dict(i, detail=notes.get(i["id"])) for i in g["items"]],
                )
                for g, name in zip(t["groups"], cn[k], strict=True)
            ]
            for c in cases:
                if c["kind"] == "原件复核":
                    r = default[0 if c["agent"].lower() == "codex" else 1]
                    if r:
                        for votes in c["votes"].values():
                            for v in votes:
                                for e in v["evidence"]:
                                    name = e["file"]
                                    anonymous = re.fullmatch(r"part-(\d+)", name)
                                    if c["uid"].startswith("H") and anonymous:
                                        part = int(anonymous[1]) - 1
                                        if 0 <= part < len(r["docs"]):
                                            name = list(r["docs"])[part]
                                    doc = r["docs"].get(name)
                                    if (
                                        doc
                                        and e["lo"]
                                        and e["quote"]
                                        and e["quote"]
                                        in "\n".join(
                                            doc["lines"][e["lo"] - 1 : e["hi"]]
                                        )
                                    ):
                                        e.update(
                                            file=name,
                                            linked=True,
                                            cn="\n".join(
                                                doc["cn"][e["lo"] - 1 : e["hi"]]
                                            ),
                                        )
    return data


def attach_reference_reviews(cases, audit):
    """A later human reading belongs to exactly one variant, not every case with the same key."""
    confirmed = {
        (r["key"], r.get("sample", r["uid"]), r["expected"], r["source"]): c["referenceReview"]
        for r in audit.get("rows", [])
        if (c := audit["cases"][r["code"]]).get("referenceReview")
    }
    for c in cases:
        if c["kind"] in ("五维", "原件复核"):
            source = "副本" if c["kind"] == "五维" else "原件"
            review = confirmed.get((c.get("key"), c.get("uid"), c.get("expected"), source))
            if review:
                c["referenceReview"] = review


def current_reader(selected="", *, audit=None):
    """Send only the current study to the browser. Keep the complete build for offline checks."""
    data = build(selected)
    for field in ("stats", "earlyStats", "earlyDoubleStats"):
        data.pop(field, None)
    ready = data.get("doubleReady") and (selected or data.get("combinedStats"))
    active = []
    for case in data["cases"]:
        if case["kind"] == "原件复核":
            if case.get("origin", "").startswith("51 项最终复核"):
                case["origin"] = "最终复核"
        elif ready and case["kind"] in ("五维", "完整副本"):
            case["kind"] = "五维"
            case["dim"] = case["dim"].removeprefix("交付")
            case.pop("stage", None)
            case.pop("originalError", None)
        else:
            continue
        active.append(case)
    data["cases"] = active
    attach_reference_reviews(active, current_audit() if audit is None else audit)
    for k, task in data["tasks"].items():
        if selected == k:
            shown = []
            for history, pos in zip(data.pop("history"), task["default"], strict=True):
                run = history[pos] if history else None
                if run:
                    run["formal"] = run["formal"][:1]
                    run["scores"] = [s for s in run["scores"] if not s["version"].startswith("extra-")]
                    for score in primary(run):
                        for vote in score["rows"].values():
                            vote.pop("prior", None)
                            if vote.get("reviews"):
                                vote["reviews"] = vote["reviews"][-1:]
                shown.append(run)
            data["currentRuns"] = shown
        task.pop("default", None)
    return data


def audit_payload(view, initial=False):
    if view == "review":
        return read(CACHE / "blind330.json")
    base = CACHE / "audit330.json"
    revised = read(CACHE / "reconciled330.json")
    if revised and base.is_file() and revised.get("revision", {}).get("base") == hashlib.sha256(base.read_bytes()).hexdigest():
        payload = read(base) if initial else revised
        payload["hasRevision"] = True
        return payload
    return read(base)


def audit_sources():
    files = [
        CACHE / name for name in (
            "audit330.json", "reconciled330.json", "natural.json", "review2.json", "review7.json",
            "判词复核/人工补审2题/AgentEval-补审-2题.json",
            "判词复核/人工补审4题/AgentEval-补审4题-已完成4题.json",
        )
    ] + [
        ROOT / "data/judge-diagnostics/full-v1-repeat/verified.json",
        ROOT / "scripts/audit_combined.py",
        *(ROOT / f"scripts/early_findings_{part}.txt" for part in ("B", "GS", "IDF", "RMT")),
    ]
    digest = hashlib.sha256()
    for path in files:
        if not path.is_file():
            return ""
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def current_audit():
    """Never substitute the historical subset for a missing or stale combined report."""
    data = read(CACHE / "combined-audit.json")
    revision = data.get("revision", {})
    if revision.get("merged") and revision.get("sourceHash") and revision["sourceHash"] == audit_sources():
        return data
    return {}


def reader_navigation(view, *, original=False, task=False, audit_ready=True):
    """Shared reader navigation. Section names are stable even on historical links."""
    prefix = ("?qwen=original" if original else "?") if task or view else ""
    sections = (
        ("summary", "整体表现"),
        ("home", "题目库"),
        ("cases", "评委分析"),
    )
    def destination(part):
        if part == "cases" and audit_ready:
            return "?audit=insights"
        return prefix + "#" + part

    primary = "".join(
        f'<a target="_self" data-page="{part}" href="{destination(part)}"'
        + (' class="active" aria-current="page"' if view and part == "cases" else "")
        + f">{title}</a>"
        for part, title in sections
    )
    review_link = (
        '<a target="_self" href="?audit=review">交付补审 · 4 题</a>'
        '<a target="_self" href="?audit=design" aria-label="评分条件人工复审">条件复审 · 22 题</a>'
        if audit_ready else ""
    )
    head = (
        '<header class="site-head"><a class="brand" target="_self" href="?">'
        '<span class="mark"><i></i><i></i><i></i></span>AgentEval</a>'
        f'<div class="mainnav" role="navigation" aria-label="主导航">{primary}</div>'
        '<details class="tool-menu"><summary>工具</summary><div>'
        f'{review_link}<a target="_self" href="?page=manage">评测管理</a>'
        '</div></details></header>'
    )
    if not audit_ready:
        return head, ""
    secondary = (
        ("insights", "核心发现"),
        ("cases", "五维可靠性测试"),
        ("results", "判词核查"),
        ("rules", "评分条件设计风险"),
    )
    subnav = "".join(
        f'<a target="_self" data-section="{part}" href="?audit=insights#{part}"'
        + (' class="active" aria-current="page"' if (view or "cases") == part else "")
        + f">{title}</a>"
        for part, title in secondary
    )
    return head, f'<nav class="analysis-nav" aria-label="评委分析">{subnav}</nav>'


def page():
    import streamlit as st

    key = st.query_params.get("task", "")
    if key not in b.catalog():
        key = ""
    view = st.query_params.get("audit", "")
    overview = view == "insights" or (
        view in {"results", "rules"}
        and set(st.query_params).issubset({"audit", "scope", "fine", "story"})
    )
    review = view in {"review", "design"}
    audit = review or view in {"insights", "results", "rules"}
    from .design_results import published
    from .audit_review import review_criteria

    design = published() if view in {"design","insights","results","rules"} or key else {}
    if review:
        from .design_review import reader_packet

        if view == "design":
            from .design_review import pending as review_material
        else:
            from .clarify import pending as review_material

        try:
            payload = reader_packet(review_material())
            if view == "design" and design and payload["version"] == design["version"]:
                payload["finalized"] = True
                payload["resume"] = dict(
                    version=design["version"],index=0,
                    answers={k:dict(variants={"design":r["label"]},reason=r["reason"]) for k,r in design["records"].items()},
                )
            if view == "review":
                audit_data = current_audit()
                payload["submitted"] = bool(audit_data.get("reviewRequests")) and not audit_data.get("pendingReviews")
        except (OSError, ValueError, KeyError, IndexError):
            st.warning("补审材料缺失或与归档不符，请核对本地交付副本和题目附件。已保存的进度不受影响。")
            return
    elif audit:
        payload = current_audit()
        if not payload:
            st.info(
                "合并核查记录缺失或已过期。归档齐全时运行 python -m scripts.audit_combined。"
            )
            return
        payload["view"] = view
        payload["designReview"] = design
        payload["criteria"] = review_criteria(payload["criteria"], design)
        if overview or st.query_params.get("subset"):
            from .audit_metrics import examples, reference_profile, reliability_panel, research

            try:
                payload["research"] = research(payload, design)
                payload["profile"] = reference_profile(payload)
                payload["research"]["subsets"]["first"] = payload["profile"]["replies"]
                if overview:
                    payload["overview"] = True
                    payload["profile"]["population"] = sum(
                        len(scoring.criteria(task)) for task in b.catalog().values()
                    )
                    payload["reliability"] = reliability_panel(payload)
                    payload["evidence"] = examples(payload)
            except (ValueError, KeyError):
                st.info("核查记录、复审结果或案例证据未对齐，暂不展示研究统计。")
                return
    else:
        audit_data = current_audit()
        payload = current_reader(key, audit=audit_data)
        payload["auditReady"] = bool(audit_data)
        if key and payload["auditReady"]:
            payload["reviewedKeys"] = [k for k in design.get("records",{}) if k.startswith(key+".")]
            payload["auditKeys"] = [
                name for name in audit_data["criteria"] if name.startswith(key + ".")
            ]
            visible = review_criteria(audit_data["criteria"], design)
            payload["riskKeys"] = [
                name for name, item in visible.items()
                if name.startswith(key + ".") and item["risk"]
            ]
    if (
        not audit
        and not key
        and not any(r for t in payload["tasks"].values() for r in t["runs"])
    ):
        st.title("逐题研究")
        st.info("当前工作区还没有真实运行。示例数据不会进入研究统计。")
        st.markdown("[查看已有示例与实验](?page=manage)")
        if st.button("运行离线示例"):
            from .views import go
            from uuid import uuid4

            eid = store.Store().submit(
                "双端对比 · 离线演示",
                ["B", "G"],
                ["codex", "dsh"],
                token=uuid4().hex,
                mode="demo",
            )
            go(3, eid)
        for item in payload["tasks"].values():
            st.markdown(
                f"[{item['title']}](?task={item['key']}) · {item['role']} · {item['level']}"
            )
        return
    if not review:
        head, subnav = reader_navigation(
            view if audit else "",
            original=bool(payload.get("original")),
            task=bool(key),
            audit_ready=payload.get("auditReady", audit),
        )
        payload["navigation"] = head + subnav if audit else head
        payload["analysisNav"] = subnav
    # The reader has its own navigation. Keep the Streamlit controls for management.
    st.markdown(
        """<style>
        [data-testid="stSidebar"], [data-testid="stHeader"], [data-testid="stSidebarCollapsedControl"] {display:none!important}
        [data-testid="stMain"] {background:white}
        [data-testid="stMainBlockContainer"] {max-width:1360px;padding:0 3rem 2rem}
        [data-testid="stMainBlockContainer"] [data-testid="stVerticalBlock"] {gap:0}
        @media(max-width:760px){[data-testid="stMainBlockContainer"]{padding:0 12px}}
        </style>""",
        unsafe_allow_html=True,
    )
    module = "clarify" if review else "audit" if audit else "study"
    component = st.components.v2.component(
        module + "_reader" if audit else "task_reader",
        css=(WEB / "study.css").read_text("utf8")
        + ((WEB / "audit.css").read_text("utf8") if audit else "")
        + ((WEB / "insights.css").read_text("utf8") if overview else "")
        + ((WEB / "clarify.css").read_text("utf8") if review else ""),
        js=(WEB / (module + ".js")).read_text("utf8")
        + "\n" + (WEB / "reader_ui.js").read_text("utf8")
        + ("\n" + (WEB / "reliability.js").read_text("utf8") if overview or module == "study" else "")
        + ("\n" + (WEB / "insights.js").read_text("utf8") if module == "audit" else ""),
    )
    component(key="read_" + (view if audit else key), data=payload)
