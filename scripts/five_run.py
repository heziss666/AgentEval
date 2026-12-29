"""Explicit paid invocation of the frozen 10-case Main regression. Offline by default."""

import argparse
import random
import time
from concurrent.futures import ThreadPoolExecutor
import json as js
import httpx

from agenteval import diagnostic_runs as api, line_api, triple, judge_archive
from scripts import five_main as f
from scripts.judge_ab import digest

STAMP = "e78d1cdddc78f4dff6c57c8bc60b767e3798c2588c70760efc2082f08d010a80"
ROOT = f.ROOT


def deck():
    samples = f.prepare()
    f.check(f.fp(samples) == STAMP, "本批输入或预设已变更")
    f.freeze(ROOT / "cases.json", samples)
    f.freeze(
        ROOT / "review.json",
        dict(
            stamp=STAMP,
            method="助手根据原题、原始附件及完整交付设计和复核。未进行独立人工盲评。",
            reviewed=True,
            protocol=line_api.TRIPLE_PROTOCOL,
            rounds=2,
            criteria=list(f.REFS),
            models=list(f.MODELS),
        ),
    )
    return samples


def schedule(cases, round_num):
    rng = random.Random(20261226)
    groups = list(f.REFS)
    rng.shuffle(groups)
    flags = {k: bool(rng.randrange(2)) for k in groups}
    if round_num == 2:
        rng.shuffle(groups)
    return [
        next(
            i
            for i, s in cases.items()
            if s["uid"] == u
            and (s["expected"] == "PASS") == bool(flags[u] ^ b ^ (round_num - 1))
        )
        for b in [0, 1]
        for u in groups
    ]


class VerifyClient:
    def __init__(self, client, case, cfg):
        self.client, self.case, self.cfg = client, case, cfg

    def post(self, url, *, json, **kwargs):
        f.check(
            url == self.cfg["endpoint"] + "/chat/completions"
            and json["model"] == self.cfg["model"],
            "模型或地址变化",
        )
        messages = json["messages"]
        f.check([m["role"] for m in messages] == ["system", "user"], "请求含多余对话")
        body = messages[1]["content"]
        f.check(
            digest(body) == self.case["user"]
            and js.loads(body) == f.payload(self.case["request"]),
            "请求与冻结版不一致",
        )
        return self.client.post(url, json=json, **kwargs)


def path(model, round_num, sid):
    return ROOT / model / f"round{round_num}" / (sid + ".json")


def replay(result, case, cfg):
    docs = case["request"]["docs"]
    key = case["request"]["item"]["id"]
    f.check(
        result["request_hashes"]
        and all(a["user"] == case["user"] for a in result["request_hashes"]),
        "请求指纹不符",
    )
    ident = result["response_ids"][-1]
    meta, _ = judge_archive.read(ident, key, docs)
    f.check(
        meta["protocol"] == line_api.TRIPLE_PROTOCOL
        and meta["provider"] == cfg["provider"],
        "提供方不一致",
    )
    dec = api.verdict(cfg, line_api.replay(ident, key, docs, advisory_refs=True), docs)
    for k in (
        "decision",
        "suggestion",
        "basis",
        "evidence",
        "usage",
        "reason",
        "citation_issues",
    ):
        f.check(dec.get(k) == result.get(k), "重放不符 " + k)


def run(model, cases, *, root=ROOT, stamp=STAMP, order=schedule):
    cfg = dict(api.config(model), triple_protocol=line_api.TRIPLE_PROTOCOL)
    pace = triple.Pace({"deepseek": 1, "kimi": 4, "qwen": 1.5}[model])
    with triple.exclusive(root / (model + ".lock")), httpx.Client() as client:
        f.freeze(root / model / "config.json", cfg)
        for rnd in (1, 2):

            def one(sid):
                case = cases[sid]
                p = root / model / f"round{rnd}" / (sid + ".json")
                p.parent.mkdir(parents=True, exist_ok=True)
                record = triple.read(p) or dict(
                    case=sid,
                    stamp=stamp,
                    model=model,
                    round=rnd,
                    history=[],
                    current=False,
                )
                f.check(
                    record["stamp"] == stamp
                    and not record["current"]
                    and record["model"] == model
                    and record["round"] == rnd
                    and record["case"] == sid,
                    "存在未确认的请求 " + sid,
                )
                if "value" in record and record["value"]["decision"] != "ERROR":
                    replay(record["value"], case, cfg)
                    return
                for attempt in range(3):
                    if not pace.wait():
                        return
                    if "value" in record:
                        record["history"].append(record.pop("value"))
                    record.update(current=True, start=time.time())
                    triple.write(p, record)
                    v = api.request(
                        model,
                        cfg,
                        dict(request=case["request"]),
                        VerifyClient(client, case, cfg),
                    )
                    record.update(value=v, current=False, end=time.time())
                    triple.write(p, record)
                    print(
                        model,
                        rnd,
                        sid,
                        v["decision"] if v["decision"] == "ERROR" else "received",
                        v["attempts"],
                        flush=True,
                    )
                    if v["decision"] != "ERROR":
                        replay(v, case, cfg)
                        break
                    reason = (v["attempts"] or [""])[-1]
                    if reason in ("HTTP 401", "HTTP 402", "HTTP 403", "HTTP 404"):
                        pace.stopped.set()
                        return
                    if reason == "HTTP 429":
                        pace.limited()
                    elif reason in (
                        "RemoteProtocolError",
                        "ReadTimeout",
                        "ConnectTimeout",
                        "ConnectError",
                        "HTTP 502",
                        "HTTP 503",
                        "HTTP 504",
                    ):
                        time.sleep(10)
                    else:
                        return

            with ThreadPoolExecutor(
                max_workers={"deepseek": 3, "kimi": 2, "qwen": 2}[model]
            ) as pool:
                list(pool.map(one, order(cases, rnd)))
            if pace.stopped.is_set():
                break
    print(model, "completed" if not pace.stopped.is_set() else "paused", flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", action="store_true")
    args = parser.parse_args()
    cases = deck()
    ready = {m: api.config(m)["ready"] for m in f.MODELS}
    print("Frozen", len(cases), STAMP, ready, flush=True)
    if args.run:
        f.check(all(ready.values()), "未就绪")
        with ThreadPoolExecutor(max_workers=3) as pool:
            futures = [pool.submit(run, m, cases) for m in f.MODELS]
            for future in futures:
                future.result()


if __name__ == "__main__":
    main()
