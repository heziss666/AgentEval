"""Isolated replay. Never enqueue Agent runs or change the historical assessments."""

from concurrent.futures import ThreadPoolExecutor
from threading import Event
import hashlib
import json
import os
import time
import uuid

import httpx
from agenteval import benchmark as b, calibration, judge
from agenteval.store import Store

ROOT = b.ROOT / "data" / "qwen-audit-v1"
BLIND = "b409dcfbcef3135bf1d13ccefd893644f5cd20e00ca855a7ffa2baf4daad3a8f"
PLAN = "9a1a7ce653724b089c173c6ae3c803dcf59683baae62264d4a46efc20c569774"


def load(p):
    return json.loads(p.read_text("utf-8-sig"))


def save(p, value, *, required=False):
    tmp = p.with_name(uuid.uuid4().hex + ".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=1), "utf8")
    # Windows can hold status.json open briefly while another view is reading it.
    try:
        for attempt in range(10):
            try:
                os.replace(tmp, p)
                return
            except PermissionError:
                if attempt == 9:
                    if (
                        not required
                        and p.name == "status.json"
                        and value.get("state") == "running"
                    ):
                        return
                    raise
                time.sleep(min(0.02 * 2**attempt, 0.6))
    finally:
        if tmp.exists() and p.name == "status.json":
            tmp.unlink(missing_ok=True)


def cases():
    db = Store()
    records = (ROOT / "original.jsonl").read_bytes()
    plan = load(ROOT / "plan.json")
    if hashlib.sha256(records).hexdigest() != BLIND or b.digest(plan) != PLAN:
        raise ValueError("审计清单变化")
    labels = [
        json.loads(line)
        for line in records.decode("utf-8-sig").splitlines()
        if line.strip()
    ]
    calibration.check(labels)
    lookup = {}
    replay = []
    for row in plan:
        task = db.task(row["run"])
        docs = db.docs(row["run"], row["version"])
        if (
            b.digest(task) != row["task"]
            or b.digest(list(docs.items())) != row["docs"]
            or db.unreadable(row["run"], row["version"])
            or task != b.catalog()[row["key"]]
        ):
            raise ValueError("归档或原始题面变化")
        if sum(map(len, docs.values())) > judge.text_limit(task, judge.config()):
            raise ValueError("请核对长文配置")
        groups = {i["id"]: (task, g, i) for g in task["groups"] for i in g["items"]}
        lookup.update(groups)
        for cid in row["ids"]:
            replay.append((row["agent"] + "-" + cid, groups[cid], docs))
    blind = []
    for x in labels:
        docs = {f"part-{i}": body for i, body in enumerate(x["materials"], 1)}
        if x["text"] != "\n\n".join(
            f"【材料 {i}】\n{v}" for i, v in enumerate(docs.values(), 1)
        ):
            raise ValueError("分件变化")
        blind.append((x["id"], lookup[x["criterion_id"]], docs))
    return labels, blind, replay


def verdict(v):
    return v.get("suggestion", v["decision"])


SAMPLE = "7d608017136250059da1786c52e31759785e74b658d1f5a2355634cb9a846288"


def seven_jobs(replay):
    sample = load(ROOT / "seven" / "sample.json")
    if b.digest(sample) != SAMPLE:
        raise ValueError("七题抽样清单变化")
    lookup = {key: (case, docs) for key, case, docs in replay}
    return [(pid, *lookup[key]) for pid, key in sorted(sample.items())]


def run(seven=False):
    from agenteval.store import config

    config()
    cfg = judge.config()
    if not (
        cfg.get("ready")
        and cfg.get("provider") == "qwen-beijing"
        and cfg.get("model") == "qwen-plus"
        and cfg.get("version") == "qwen-lines-2"
    ):
        raise ValueError("千问北京配置未就绪")
    labels, blind, replay = cases()
    stamp = dict(config=cfg, plan=PLAN, blind=BLIND, policy=judge.AUTO_POLICY)
    dest_root = ROOT
    if seven:
        if load(ROOT / "stamp.json") != stamp:
            raise ValueError("七题与原校准配置不匹配")
        dest_root = ROOT / "seven"
        blind = seven_jobs(replay)
        stamp["sample"] = SAMPLE
    stampfile = dest_root / "stamp.json"
    if stampfile.exists() and load(stampfile) != stamp:
        raise ValueError("配置已变化")
    save(stampfile, stamp)
    halt = Event()

    def transient(value):
        return any(
            x.startswith("HTTP ") or "Timeout" in x or "Connect" in x or "Protocol" in x
            for x in value.get("attempts", [])
        )

    def phase(name, jobs, parallel):
        dest = dest_root / name
        dest.mkdir(exist_ok=True)

        def path(key):
            return dest / (key + ".json")

        values = {}
        todo = []
        for key, case, docs in jobs:
            if path(key).exists():
                record = load(path(key))
                if record["version"] != b.digest(stamp) or record["input"] != b.digest(
                    [case, list(docs.items())]
                ):
                    raise ValueError("断点不匹配")
                if record["value"]["decision"] != "ERROR" or not transient(
                    record["value"]
                ):
                    values[key] = record["value"]
                    continue
            todo.append((key, case, docs))

        def status(state, detail=""):
            save(
                dest_root / "status.json",
                dict(
                    phase=name,
                    done=len(values),
                    total=len(jobs),
                    state=state,
                    detail=detail,
                    updated=time.time(),
                    pid=os.getpid(),
                ),
            )

        status("running")
        errors = []

        def ask(job):
            key, case, docs = job
            if halt.is_set():
                return key, None
            start = time.time()
            v = judge.ask(*case, docs, client=api, halt=halt)
            if v.get("attempts"):
                record = dict(
                    version=b.digest(stamp),
                    input=b.digest([case, list(docs.items())]),
                    value=v,
                    start=start,
                    end=time.time(),
                )
                if path(key).exists():
                    old = load(path(key))
                    record["previous_attempts"] = (
                        old.get("previous_attempts", []) + old["value"]["attempts"]
                    )
                save(path(key), record)
            return key, v

        with (
            httpx.Client(timeout=120, follow_redirects=False) as api,
            ThreadPoolExecutor(max_workers=parallel) as pool,
        ):
            for key, v in pool.map(ask, todo):
                if v is None:
                    continue
                if v["decision"] == "ERROR" and transient(v):
                    if v.get("attempts"):
                        errors.append((key, v["attempts"]))
                    if len(errors) >= 3:
                        halt.set()
                else:
                    values[key] = v
                status("running")
        if len(values) != len(jobs):
            status("paused", str(errors[:3]))
            return None
        status("complete")
        return [values[k] for k, _, _ in jobs]

    rounds = []
    for j in (1, 2):
        result = phase("round" + str(j), blind, 4)
        if result is None:
            return
        rounds.append(list(map(verdict, result)))
    if seven:
        save(
            dest_root / "rounds.json", dict(ids=[k for k, _, _ in blind], rounds=rounds)
        )
        save(
            dest_root / "status.json",
            dict(
                state="finished",
                phase="round2",
                done=len(blind),
                total=len(blind),
                updated=time.time(),
            ),
        )
        return
    metrics = calibration.screen(labels, *rounds)
    save(
        ROOT / "screen.json",
        dict(metrics, blind_sha256=BLIND, rounds=rounds, config=cfg),
    )
    result = phase("replay", replay, 5)
    if result is None:
        return
    save(
        ROOT / "status.json",
        dict(
            state="finished",
            phase="replay",
            done=len(result),
            total=len(replay),
            updated=time.time(),
        ),
    )


def main():
    import msvcrt

    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--seven", action="store_true")
    seven = parser.parse_args().seven
    folder = ROOT / "seven" if seven else ROOT
    with (folder / "run.lock").open("a+b") as f:
        f.seek(0)
        try:
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            return
        try:
            run(seven=seven)
        except Exception as exc:
            save(
                folder / "status.json",
                dict(state="error", detail=type(exc).__name__, updated=time.time()),
            )
            raise
        finally:
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)


if __name__ == "__main__":
    main()
