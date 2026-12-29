"""One matched pair per opt-in subprocess. Independent of Store and formal workers."""

from contextlib import contextmanager
import os
import re
import subprocess
import sys
from threading import Event
import time
import uuid

import httpx
import psutil
from . import diagnostics as d, benchmark, judge, kimi_judge, qwen_judge, deepseek_judge
from .line_api import TRIPLE_PROTOCOL
from scripts.judge_ab import Variant
from scripts.report_judge_ab import messages

PROVIDERS = {"deepseek": deepseek_judge, "kimi": kimi_judge, "qwen": qwen_judge}


def config(model):
    module = PROVIDERS[model]
    return dict(module.config(module.URL, module.MODEL), main_full_text_limit=220000)


def pair_ids(pid):
    if pid.startswith("完整/"):
        return tuple("V" + k for k in d.PAIRS[pid[3:]])
    return d.PAIRS[pid]


def snapshot(pair, model):
    from . import full_pairs as f

    cases = f.frozen() if pair.startswith("完整/") else d.samples()
    cfg = config(model)
    subset = {k: cases[k] for k in pair_ids(pair)}
    prompt = messages(next(iter(subset.values())))[0]
    return dict(
        pair=pair,
        model=model,
        config=cfg,
        version="A",
        system_hash=d.fingerprint(prompt),
        policy=judge.AUTO_POLICY,
        corpus=d.fingerprint(subset),
        inputs={k: s["input_hash"] for k, s in subset.items()},
    ), subset


def location(rid):
    if not re.fullmatch("[a-f0-9]{32}", rid):
        raise ValueError("试跑编号错误")
    return d.ROOT / "runs" / rid / "status.json"


def running(r):
    if r["state"] not in ("running", "queued"):
        return False
    if r.get("pid"):
        try:
            return abs(psutil.Process(r["pid"]).create_time() - r["owner_start"]) < 0.01
        except psutil.Error:
            return False
    return time.time() - r["updated"] < 30


def get(rid):
    r = d.load(location(rid))
    if r["state"] in ("running", "queued") and not running(r):
        r["state"] = "interrupted"
    return r


def recent():
    for p in sorted(
        (d.ROOT / "runs").glob("*/status.json"),
        key=lambda x: x.stat().st_mtime,
        reverse=True,
    ):
        yield get(p.parent.name)


@contextmanager
def locked():
    d.ROOT.mkdir(parents=True, exist_ok=True)
    with (d.ROOT / "trial.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise ValueError("已有试跑正在提交") from exc
        yield


def checkpoint(r, state):
    r.update(state=state, updated=time.time())
    # This is the durable result too, not a disposable progress notification.
    d.save(location(r["id"]), r, required=True)


def submit(pair, model, resume=None):
    with locked():
        if any(running(r) for r in recent()):
            raise ValueError("请等待当前试跑完成")
        stamp, _ = snapshot(pair, model)
        if not stamp["config"]["ready"]:
            raise ValueError("请在项目 .env 中配置所选 Judge")
        if resume:
            r = get(resume)
            if r["stamp"] != stamp:
                raise ValueError("输入或配置已变化，请新建试跑")
            if r["state"] not in ("paused", "interrupted", "error"):
                raise ValueError("当前批次无需续跑")
        else:
            rid = uuid.uuid4().hex
            location(rid).parent.mkdir(parents=True, exist_ok=False)
            r = dict(id=rid, created=time.time(), stamp=stamp, rows={}, history={})
        r.update(pid=None, problem="", current=None)
        checkpoint(r, "queued")
        try:
            subprocess.Popen(
                [
                    sys.executable,
                    "-X",
                    "utf8",
                    "-m",
                    "agenteval.diagnostic_runs",
                    r["id"],
                ],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                cwd=benchmark.ROOT,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except OSError:
            r["problem"] = "无法启动试跑进程"
            checkpoint(r, "error")
            raise
        return r["id"]


def request(model, cfg, s, client):
    p = s["request"]
    adapter = Variant(client, "A")
    start = time.time()
    outcome = PROVIDERS[model].ask(
        cfg, p["task"], p["group"], p["item"], p["docs"], judge.unique, adapter, Event()
    )
    v = verdict(cfg, outcome, p["docs"])
    v.update(request_hashes=adapter.requests, elapsed_s=round(time.time() - start, 2))
    return v


def verdict(cfg, outcome, docs):
    # Only the versioned three-provider experiment can accept citation warnings.
    # Formal scoring and historical diagnostics retain the grounded policy.
    if cfg.get("triple_protocol") == TRIPLE_PROTOCOL and outcome.get("citation_issues"):
        v = d.public_verdict(outcome)
        v["citation_issues"] = outcome["citation_issues"]
        v["decision"] = outcome["suggestion"]
    else:
        v = d.public_verdict(judge.automatic(outcome, docs))
    return v


def execute(rid):
    # Only a queued record created by the explicit UI action may start.
    for _ in range(50):
        try:
            with locked():
                r = get(rid)
                if r["state"] != "queued":
                    return
                r.update(pid=os.getpid(), owner_start=psutil.Process().create_time())
                checkpoint(r, "running")
            break
        except ValueError:
            time.sleep(0.1)
    else:
        return
    try:
        st = r["stamp"]
        model = st["model"]
        stamp, subset = snapshot(st["pair"], model)
        if st != stamp or not stamp["config"]["ready"]:
            raise ValueError("配置不匹配")
        with httpx.Client() as client:
            for k, s in subset.items():
                prev = r["rows"].get(k)
                if prev and prev["decision"] in d.DECISIONS:
                    continue
                r["current"] = k
                checkpoint(r, "running")
                interval = 21 if model == "kimi" else 2
                time.sleep(max(0, interval - (time.time() - r.get("last_start", 0))))
                r["last_start"] = time.time()
                checkpoint(r, "running")
                v = request(model, stamp["config"], s, client)
                if prev:
                    r["history"].setdefault(k, []).append(prev)
                r["rows"][k] = v
                if v["decision"] == "ERROR":
                    r["problem"] = v.get("reason", "调用异常")
                    checkpoint(r, "paused")
                    return
                checkpoint(r, "running")
        r["current"] = None
        checkpoint(r, "finished")
    except Exception as exc:
        r["problem"] = "试跑中断，检查本机配置与样本版本 · " + type(exc).__name__
        checkpoint(r, "error")


if __name__ == "__main__":
    execute(sys.argv[1])
