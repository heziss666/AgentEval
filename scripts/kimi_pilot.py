"""Paired trials on frozen variants. No scores are written to the experiment DB."""

from hashlib import sha256
import json
import os
import random
import time
from threading import Event

import httpx

from agenteval import benchmark, judge
from scripts.qwen_audit import save

ROOT = benchmark.ROOT / "data" / "kimi-pilot"
DIGEST = "c690b40e5a84372577acb75be32a8d412f87de2e3c12db064fe6a66fcc3e2475"
INTERVAL_SECONDS = 21
PAIRS = {
    "只改另一项信息，目标判定应保持": ((1, 3), (5, 7), (2, 6), (4, 8)),
    "改动目标信息，判定应翻转": ((1, 5), (3, 7), (2, 4), (6, 8)),
    "删去一处明细，仍应通过": ((9, 10), (9, 11)),
    "删去最后一处明细，应改判失败": ((10, 12), (11, 12)),
    "事件编号或字段错配，应改判失败": ((13, 14), (13, 15), (13, 16)),
}


def compare(samples, rows):
    """Each pair counts only if both ends agree with the proposed labels."""
    table = []
    expected = {s["id"]: s["expected"] for s in samples}

    def get(rep, cid):
        return rows.get(f"{rep}-{cid}", {}).get("decision", "—")

    for s in samples:
        cid = s["id"]
        table.append(
            {
                "样本": cid,
                "条件": s["criterion"],
                "改动": s["change"],
                "预期": expected[cid],
                "第一轮": get(1, cid),
                "第二轮": get(2, cid),
            }
        )
    pairs = []
    for name, endpoints in PAIRS.items():
        counts = {"对照": name}
        for rep, title in [(1, "第一轮"), (2, "第二轮")]:
            hits = sum(
                all(get(rep, cid) == expected[cid] for cid in (f"C{a:02}", f"C{b:02}"))
                for a, b in endpoints
            )
            counts[title] = f"{hits}/{len(endpoints)}"
        pairs.append(counts)
    return table, pairs


def cases():
    raw = (ROOT / "cases.json").read_bytes()
    if sha256(raw).hexdigest() != DIGEST:
        raise ValueError("样本校验未通过")
    return json.loads(raw)["cases"]


def run():
    cfg = judge.config()
    if cfg.get("provider") != "moonshot-cn" or not cfg["ready"]:
        raise ValueError("Kimi 未配置")
    samples = cases()
    path = ROOT / "results.json"
    stamp = dict(config=cfg, sample=DIGEST, policy=judge.AUTO_POLICY)
    report = (
        json.loads(path.read_text("utf8"))
        if path.exists()
        else dict(stamp=stamp, rows={})
    )
    if report["stamp"] != stamp:
        raise ValueError("配置已变化")
    rows = report["rows"]
    halt = Event()

    def update(state):
        report.update(state=state, updated=time.time(), pid=os.getpid())
        save(path, report)

    def ask(payload):
        time.sleep(max(0, report.get("last_start", 0) + INTERVAL_SECONDS - time.time()))
        report["last_start"] = time.time()
        outcome = judge.ask(**payload, client=client, halt=halt)
        return judge.automatic(outcome, payload["docs"])

    with httpx.Client() as client:
        if report.get("probe", {}).get("decision") != "PASS":
            update("probe")
            report["probe"] = ask(
                dict(
                    task={"prompt": "Report the number of books."},
                    group={"question": "Is the number correct?"},
                    item={"id": "TEST.01", "text": "States a total of 17 books."},
                    docs={"test.txt": "The total number of books is 17."},
                )
            )
            if report["probe"]["decision"] != "PASS":
                update("probe_failed")
                return
        for rep in (1, 2):
            jobs = samples.copy()
            random.Random(20261224 + rep).shuffle(jobs)
            for sample in jobs:
                key = str(rep) + "-" + sample["id"]
                if key in rows and rows[key]["decision"] != "ERROR":
                    continue
                if key in rows:
                    report.setdefault("previous_attempts", {}).setdefault(
                        key, []
                    ).append(rows.pop(key))
                report["current"] = key
                update("running")
                rows[key] = ask(sample["request"])
                if halt.is_set() or (
                    rows[key]["decision"] == "ERROR"
                    and any(a.startswith("HTTP") for a in rows[key].get("attempts", []))
                ):
                    update("paused")
                    return
                update("running")
        update(
            "finished"
            if all(v["decision"] != "ERROR" for v in rows.values())
            else "partial"
        )


if __name__ == "__main__":
    import msvcrt

    with (ROOT / "run.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            raise SystemExit("another pilot is active")
        run()
