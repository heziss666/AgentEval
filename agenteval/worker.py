"""Own all external executions in a worker independent from Streamlit."""

import argparse
import json
import os
import threading
import time
from . import demo, scoring, judge, artifacts, benchmark, bridge
from .store import Store, js, score_stamp


FILE_ONLY_POLICY = """# Local execution restrictions

Work only inside the assigned working directory. Use non-interactive, file-based tools or libraries for document processing. Never launch or automate desktop applications, including Microsoft Office, Word, Excel, PowerPoint, COM/ActiveX, or user interface automation. Do not enumerate, control or terminate system processes, other applications, or user sessions. Do not use Stop-Process, taskkill or equivalent commands. Do not change user settings. If a tool is unavailable use a different file-based method, or report the limitation. Do not send messages or upload files to external services.
"""


def run(db, r):
    rid = r["id"]
    task = db.task(rid)
    try:
        if r["mode"] == "demo":
            docs, _ = demo.sample(task, r["agent"])
            for i, f in enumerate(task["files"]):
                db.emit(
                    rid,
                    dict(kind="tool_call", call_id=str(i), summary="模拟读取 " + f),
                    "demo",
                )
                db.emit(
                    rid,
                    dict(
                        kind="tool_result",
                        call_id=str(i),
                        summary="模拟返回 · "
                        + (
                            "账本末行余额 1621.50"
                            if f.startswith("ledger")
                            else f + " 数据已读取"
                        ),
                    ),
                    "demo",
                )
            db.finish(r, dict(state="succeeded", trace_status="ready"), docs, [])
            return
        from . import runtime

        workspace = db.workspace(rid)
        benchmark.stage(task, workspace)
        # Operational constraint only. Outside delivered files, common to both CLIs.
        guard = workspace.parent / "AGENTS.md"
        if guard.exists():
            if guard.is_symlink() or guard.read_text("utf8") != FILE_ONLY_POLICY:
                raise ValueError("任务运行限制与预期不符")
        else:
            with guard.open("x", encoding="utf8") as handle:
                handle.write(FILE_ONLY_POLICY)
        last = 0
        stopped = False

        def cancelled():
            nonlocal last, stopped
            if time.monotonic() - last > 1:
                stopped = db.pulse(rid)
                last = time.monotonic()
            return stopped

        def invoke(payload):
            return runtime.execute(
                r["agent"],
                workspace,
                payload,
                r["timeout"],
                cancelled,
                lambda event: db.emit(rid, event),
                r["model"],
            )

        out = bridge.run_case(
            rid, benchmark.public_task(task)["prompt"], invoke, r["timeout"]
        )
        docs, warnings = artifacts.collect(workspace, task, out["final"])
        db.finish(r, out, docs, warnings)
    except Exception as exc:
        db.finish(
            r,
            dict(state="failed", error=f"调度或归档失败 · {type(exc).__name__}"),
            {},
            [],
        )


def grade(db, a):
    sid = a["id"]
    try:
        rid = a["run"]
        r = db.run(rid)
        if a["fingerprint"] != score_stamp(r, json.loads(a["config"])):
            db.complete(sid, "评分规则在排队后发生变化，请用当前版本完整重评")
            return
        task = db.task(rid)
        docs = db.docs(rid, sid)
        if r["mode"] == "demo":
            _, items = demo.sample(task, r["agent"])
        else:
            items = scoring.rules(task, docs, db.unreadable(rid, sid))
        if a["engine"] in judge.ENGINES and json.loads(a["config"]) != judge.settings(
            a["engine"]
        ):
            raise ValueError("Judge 配置变化")
        prev = db.sheet(rid, a["base"]) if a["base"] else None
        pending = []
        for g in task["groups"]:
            for criterion in g["items"]:
                key = criterion["id"]
                value = items[key]
                old = prev["items"].get(key) if prev else None
                if old and old["decision"] != "ERROR":
                    db.inherit(sid, a["base"], key)
                    continue
                elif a["engine"] in judge.ENGINES and value["route"] == "Judge":
                    pending.append((g, criterion))
                    continue
                db.save_item(sid, key, value)

        halt = threading.Event()

        def one(pair):
            group, item = pair
            return item["id"], judge.ask(task, group, item, docs, halt=halt)

        if pending:
            with judge.batch() as dispatch:
                for key, value in dispatch(one, pending):
                    if a["engine"] == "auto":
                        value = judge.automatic(value, docs)
                    db.save_item(sid, key, value)
        db.complete(sid)
    except Exception as exc:
        db.complete(sid, f"评分失败 · {type(exc).__name__}，请检查归档或 Judge 配置")


def step(db):
    a = db.claim_score()
    if a:
        grade(db, a)
        return True
    r = db.claim()
    if r:
        run(db, r)
        return True
    return False


def serve(db):
    def heartbeat():
        while True:
            with db.tx() as c:
                c.execute(
                    "insert or replace into health values('worker',?,?)",
                    (js(os.getpid()), time.time()),
                )
            time.sleep(5)

    db.recover()
    threading.Thread(target=heartbeat, daemon=True).start()
    last = 0
    while True:
        if time.monotonic() - last > 30:
            db.recover()
            last = time.monotonic()
        if not step(db):
            time.sleep(0.65)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--drain", action="store_true")
    db = Store()
    if parser.parse_args().drain:
        while step(db):
            pass
    else:
        serve(db)
