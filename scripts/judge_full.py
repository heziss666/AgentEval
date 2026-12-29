"""One A-only pass per provider on the fixed 30 full submissions; no Agent or DB writes."""

import argparse
import time
import random
import httpx
from agenteval import full_pairs as f, diagnostic_runs as runs, diagnostics as d, judge
from scripts.report_judge_ab import messages
from scripts.judge_ab import digest


def run(model):
    samples = f.frozen()
    path = f.ROOT / (model + ".json")
    cfg = runs.config(model)
    f.require(cfg["ready"], "请在本机配置 Judge")
    ids = sorted(samples)
    random.Random(556901).shuffle(ids)
    prompt = messages(samples[ids[0]])[0]
    stamp = dict(
        corpus=f.HASH,
        model=model,
        config=cfg,
        version="A",
        system=digest(prompt),
        policy=judge.AUTO_POLICY,
        order=ids,
    )
    data = d.load(path) if path.exists() else dict(stamp=stamp, rows={}, history={})
    f.require(data["stamp"] == stamp, "试跑配置不一致")
    for s in samples.values():
        p = s["request"]
        f.require(
            sum(map(len, p["docs"].values())) <= judge.text_limit(p["task"], cfg),
            "超长",
        )
        f.require(d.fingerprint(p) == s["input_hash"], "交付已改变")

    def save(state):
        data.update(state=state, updated=time.time())
        d.save(path, data, required=True)

    with httpx.Client(follow_redirects=False) as client:
        for k in ids:
            prev = data["rows"].get(k)
            if prev and not prev.get("transient"):
                continue
            if prev and data["history"].get(k):
                continue
            s = samples[k]
            for attempt in range(2):
                if prev:
                    data["history"].setdefault(k, []).append(prev)
                data["current"] = k
                save("running")
                wait = 21 if model == "kimi" else 2
                time.sleep(max(0, data.get("start", 0) + wait - time.time()))
                data["start"] = time.time()
                save("running")
                v = runs.request(model, cfg, s, client)
                v.update(
                    input_hash=s["input_hash"], started=data["start"], ended=time.time()
                )
                errors = v.get("attempts", [])
                if v["decision"] == "ERROR" and any(
                    x.startswith("HTTP ") or "Timeout" in x or "Connect" in x
                    for x in errors
                ):
                    v["transient"] = True
                data["rows"][k] = v
                save("running")
                print(model, len(data["rows"]), k, v["decision"], errors, flush=True)
                if not v.get("transient"):
                    break
                if (
                    errors == ["HTTP 429"]
                    and not data["history"].get(k)
                    and not attempt
                ):
                    save("cooldown")
                    time.sleep(66)
                    prev = v
                    continue
                save("paused")
                return
    save("finished")


if __name__ == "__main__":
    import msvcrt

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", choices=f.PROVIDERS)
    model = parser.parse_args().model
    with (f.ROOT / (model + ".lock")).open("a+b") as handle:
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        run(model)
