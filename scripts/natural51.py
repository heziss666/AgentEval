"""Isolated two-pass scoring of the 51 archived natural samples."""

import os
import time
import random
import sys
import msvcrt
from concurrent.futures import ThreadPoolExecutor
import httpx
from agenteval import diagnostic_runs as r, judge
from scripts import qwen_audit as q
from scripts.report_judge_ab import messages
from scripts.judge_ab import digest

BASE = q.ROOT.parent / "natural51-v1"


def inputs(model):
    cfg = r.config(model)
    os.environ.update(
        AGENTEVAL_JUDGE_URL=cfg["endpoint"],
        AGENTEVAL_JUDGE_MODEL=cfg["model"],
        AGENTEVAL_MAIN_FULL_TEXT="1",
    )
    _, first, replay = q.cases()
    data = {}
    for key, case, docs in first + q.seven_jobs(replay):
        checksum = q.b.digest([case, list(docs.items())])
        folder = q.ROOT / "seven" if key.startswith("P") else q.ROOT
        for n in [1, 2]:
            if q.load(folder / f"round{n}" / (key + ".json"))["input"] != checksum:
                raise ValueError(key)
        task, group, item = case
        if sum(map(len, docs.values())) > judge.text_limit(task, cfg):
            raise ValueError(key)
        s = dict(
            request=dict(task=task, group=group, item=item, docs=docs),
            checksum=checksum,
        )
        system, user = messages(s)
        s["hashes"] = dict(system=digest(system), user=digest(user))
        data[key] = s
    assert len(data) == 51
    return cfg, data


def run(model):
    cfg, data = inputs(model)
    if not cfg["ready"]:
        raise ValueError("missing Judge key")
    folder = BASE / model
    folder.mkdir(parents=True, exist_ok=True)
    stamp = dict(
        config=cfg,
        policy=judge.AUTO_POLICY,
        inputs={k: s["hashes"] for k, s in data.items()},
    )
    meta = folder / "manifest.json"
    if meta.exists() and q.load(meta) != stamp:
        raise ValueError("configuration mismatch")
    q.save(meta, stamp, required=True)

    def job(key):
        s = data[key]
        path = folder / f"{n}-{key}.json"
        if path.exists():
            prior = q.load(path)
            if prior["input"] != s["checksum"]:
                raise ValueError(key)
            if not prior.get("transient") or prior.get("history"):
                return
        else:
            prior = None
        start = time.time()
        result = r.request(model, cfg, s, client)
        if result["request_hashes"][0] != s["hashes"] or any(
            h["user"] != s["hashes"]["user"] for h in result["request_hashes"]
        ):
            raise ValueError(key)
        transient = any(
            t.startswith("HTTP ") or "Timeout" in t or "Connect" in t or "Protocol" in t
            for t in result["attempts"]
        )
        rec = dict(
            input=s["checksum"],
            start=start,
            end=time.time(),
            value=result,
            transient=transient,
            history=[prior] if prior else [],
        )
        q.save(path, rec, required=True)
        print(
            model,
            n,
            key,
            result["decision"],
            result["attempts"],
            result["elapsed_s"],
            flush=True,
        )
        return result["attempts"] if transient else None

    with (
        (folder / "run.lock").open("a+b") as lock,
        httpx.Client(follow_redirects=False) as client,
    ):
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        delay = 0
        for n in (1, 2):
            keys = list(data)
            random.Random(9010 + n).shuffle(keys)
            size = 4 if model == "deepseek" else 1
            with ThreadPoolExecutor(max_workers=size) as pool:
                for j in range(0, len(keys), size):
                    subset = keys[j : j + size]
                    if delay:
                        time.sleep(delay)
                    errors = list(pool.map(job, subset))
                    for k, err in zip(subset, errors):
                        if err == ["HTTP 429"]:
                            time.sleep(66)
                            if model == "kimi":
                                delay = 16
                            err = job(k)
                        if err and any(
                            x
                            in (
                                "HTTP 401",
                                "HTTP 402",
                                "HTTP 403",
                                "HTTP 404",
                                "HTTP 429",
                            )
                            for x in err
                        ):
                            raise SystemExit("paused")
            print("round complete", n, flush=True)


if __name__ == "__main__":
    if sys.argv[1:] not in (["deepseek", "--run"], ["kimi", "--run"]):
        raise SystemExit("specify provider and --run")
    run(sys.argv[1])
