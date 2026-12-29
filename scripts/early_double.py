"""Replay or extend the fixed early full-v1 controls. No network unless --run."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import time

import httpx

from agenteval import diagnostic_runs as api, diagnostics as d, full_pairs as f
from agenteval import judge, judge_archive, line_api, triple
from scripts.judge_ab import digest
from scripts.report_judge_ab import messages

ROOT = d.ROOT / "full-v1-repeat"
REPAIR = ("qwen", 1, "VN09")
MODELS = ("deepseek", "kimi", "qwen")
VALID = ("PASS", "FAIL")
check = f.require


def schedule(stamp):
    # Reverse the order within every pair. The original VN09 must be retried
    # independently, and is not counted as a third vote.
    if stamp["model"] == REPAIR[0]:
        yield REPAIR[1:]
    for sid in reversed(stamp["order"]):
        yield 2, sid


def location(m, rnd, sid):
    return ROOT / m / f"round{rnd}" / (sid + ".json")


def sources(cases, model, *, require_live=False):
    data = d.load(f.ROOT / (model + ".json"))
    stamp = data["stamp"]
    check(
        model in MODELS
        and stamp["model"] == model
        and stamp["version"] == "A"
        and stamp["policy"] == judge.AUTO_POLICY
        and stamp["corpus"] == f.HASH
        and d.fingerprint(cases) == f.HASH,
        "原始实验版本不匹配",
    )
    check(
        len(cases) == len(stamp["order"]) == 30
        and set(stamp["order"]) == set(cases) == set(data["rows"]),
        "原始样本不全",
    )
    cfg = stamp["config"]
    if require_live:
        check(cfg == api.config(model) and cfg["ready"], model + " 配置已变或未就绪")
    for sid, c in cases.items():
        first = data["rows"][sid]
        req = c["request"]
        sys, body = messages(c)
        check(
            d.fingerprint(req) == first["input_hash"] == c["input_hash"]
            and digest(sys) == stamp["system"]
            and first["request_hashes"][0]
            == dict(system=digest(sys), user=digest(body))
            and sum(map(len, req["docs"].values()))
            <= judge.text_limit(req["task"], cfg),
            sid + " 输入或提示词变化",
        )
        check(
            first["decision"] in (("ERROR",) if (model, 1, sid) == REPAIR else VALID),
            "首轮判定变化",
        )
    return data


class LockedRequest:
    def __init__(self, client, cfg, original):
        self.client, self.cfg, self.first = client, cfg, original
        self.n = 0

    def post(self, url, *, json, **kwargs):
        parts = json["messages"]
        check(
            url == self.cfg["endpoint"] + "/chat/completions"
            and json["model"] == self.cfg["model"]
            and [v["role"] for v in parts] == ["system", "user"]
            and digest(parts[1]["content"]) == self.first["user"]
            and (self.n or digest(parts[0]["content"]) == self.first["system"]),
            "请求偏离冻结版本",
        )
        self.n += 1
        return self.client.post(url, json=json, **kwargs)


def identity(m, rnd, sid, data):
    return dict(
        model=m,
        round=rnd,
        case=sid,
        stamp=d.fingerprint(data["stamp"]),
        first=d.fingerprint(data["rows"][sid]),
    )


def _binding(record, m, rnd, sid, data, case):
    check(
        all(record.get(k) == v for k, v in identity(m, rnd, sid, data).items())
        and record.get("current") is False,
        "判定或来源不匹配",
    )
    first, value = data["rows"][sid], record["value"]
    req, cfg = case["request"], data["stamp"]["config"]
    check(
        value["request_hashes"][0] == first["request_hashes"][0]
        and all(
            h["user"] == first["request_hashes"][0]["user"]
            for h in value["request_hashes"]
        )
        and value["input_hash"] == case["input_hash"],
        "请求摘要不符",
    )
    ident = value["response_ids"][-1]
    key, docs = req["item"]["id"], req["docs"]
    meta, _ = judge_archive.read(ident, key, docs)
    check(
        meta["model"] == cfg["model"]
        and meta["provider"] == cfg["provider"]
        and meta["protocol"] is None,
        "原版配置不符",
    )
    check(meta["attempt"] == len(value["request_hashes"]), "末次响应记录不完整")
    return ident, key, docs, cfg, value


def validate(record, m, rnd, sid, data, case):
    ident, key, docs, cfg, value = _binding(record, m, rnd, sid, data, case)
    actual = api.verdict(cfg, line_api.replay(ident, key, docs), docs)
    for k in (
        "decision",
        "suggestion",
        "basis",
        "evidence",
        "reason",
        "usage",
        "response_model",
    ):
        check(actual.get(k) == value.get(k), "重放结果不符 " + k)
    return value


def read_vote(record, m, rnd, sid, data, case):
    """Read only the final response. Apply the citation exception to diagnostics only."""
    if record["value"]["decision"] != "ERROR":
        return validate(record, m, rnd, sid, data, case)
    ident, key, docs, cfg, value = _binding(record, m, rnd, sid, data, case)
    try:
        line_api.replay(ident, key, docs)
    except (ValueError, IndexError):
        pass
    else:
        raise ValueError("严格重放与归档异常不一致")
    parsed = line_api.replay(ident, key, docs, advisory_refs=True)
    check(
        parsed.get("citation_issues") and parsed.get("suggestion") in VALID,
        "非引用异常，不能按判定计入",
    )
    diagnostic = api.verdict(
        dict(cfg, triple_protocol=line_api.TRIPLE_PROTOCOL), parsed, docs
    )
    return {**value, **diagnostic, "strict_decision": value["decision"]}


def verified_index(cases, inputs):
    """Build a distinct read-only index only after all 91 logical requests replay."""
    index = dict(corpus=f.HASH, baseline={}, second={}, repair={}, version=1)
    seen = set()
    for m, data in inputs.items():
        index["baseline"][m] = d.fingerprint(data["rows"])
        index["second"][m] = {}
        for rnd, sid in schedule(data["stamp"]):
            record = triple.read(location(m, rnd, sid))
            check(
                record.get("value") and not record["current"],
                f"{m} {sid} 第{rnd}轮未完成",
            )
            value = read_vote(record, m, rnd, sid, data, cases[sid])
            ident = value["response_ids"][-1]
            check(value["decision"] in VALID and ident not in seen, "重复响应或缺判")
            seen.add(ident)
            if (m, rnd, sid) == REPAIR:
                index["repair"][sid] = value
            else:
                index["second"][m][sid] = value
    check(len(seen) == 91, "补跑数量异常")
    return index


def run(model, cases, data):
    cfg = data["stamp"]["config"]
    pace = triple.Pace({"deepseek": 1.2, "kimi": 4, "qwen": 1.7}[model])
    ROOT.mkdir(parents=True, exist_ok=True)
    with (
        triple.exclusive(ROOT / (model + ".lock")),
        httpx.Client(follow_redirects=False) as client,
    ):

        def one(job):
            rnd, sid = job
            case = cases[sid]
            file = location(model, rnd, sid)
            file.parent.mkdir(exist_ok=True, parents=True)
            core = identity(model, rnd, sid, data)
            record = triple.read(file) or dict(core, history=[], current=False)
            check(
                all(record.get(k) == v for k, v in core.items())
                and not record["current"],
                "已启动或来源变化 " + sid,
            )
            if record.get("value", {}).get("decision") in d.DECISIONS:
                validate(record, model, rnd, sid, data, case)
                return
            if record.get("value", {}).get("response_ids") and record["value"][
                "attempts"
            ][-1] in ("ValueError", "IndexError"):
                # Never resample an available decision in search of better citations.
                read_vote(record, model, rnd, sid, data, case)
                return
            for _ in range(2):
                if len(record["history"]) >= 2 or not pace.wait():
                    return
                if "value" in record:
                    record["history"].append(record.pop("value"))
                record.update(current=True, started=time.time())
                triple.write(file, record)
                guard = LockedRequest(
                    client, cfg, data["rows"][sid]["request_hashes"][0]
                )
                value = api.request(model, cfg, case, guard)
                value["input_hash"] = case["input_hash"]
                record.update(current=False, value=value, ended=time.time())
                triple.write(file, record)
                print(model, rnd, sid, value["decision"], value["attempts"], flush=True)
                if value["decision"] in d.DECISIONS:
                    validate(record, model, rnd, sid, data, case)
                    return
                reason = (value["attempts"] or [""])[-1]
                if reason in {"HTTP 401", "HTTP 402", "HTTP 403", "HTTP 404"}:
                    pace.stopped.set()
                    return
                if reason == "HTTP 429":
                    pace.limited()
                elif (
                    reason.startswith("HTTP ")
                    or "Timeout" in reason
                    or "Connect" in reason
                ):
                    time.sleep(10)
                else:
                    return

        jobs = list(schedule(data["stamp"]))
        one(jobs[0])
        if pace.stopped.is_set():
            return
        if not triple.read(location(model, *jobs[0]))["value"].get("response_ids"):
            print(model, "没有收到响应，暂停", flush=True)
            return
        with ThreadPoolExecutor(max_workers=3 if model == "deepseek" else 2) as pool:
            list(pool.map(one, jobs[1:]))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--run", action="store_true")
    p.add_argument(
        "--index", action="store_true", help="本地重放，生成与原判分离的只读索引"
    )
    args = p.parse_args()
    cases = f.frozen()
    inputs = {m: sources(cases, m, require_live=args.run) for m in MODELS}
    if args.run:
        with ThreadPoolExecutor(max_workers=3) as pool:
            list(pool.map(lambda m: run(m, cases, inputs[m]), MODELS))
    for m, data in inputs.items():
        jobs = list(schedule(data["stamp"]))
        valid = 0
        for rnd, sid in jobs:
            record = triple.read(location(m, rnd, sid))
            if record.get("value") and not record.get("current"):
                valid += (
                    read_vote(record, m, rnd, sid, data, cases[sid])["decision"]
                    in VALID
                )
        print(m, valid, "/", len(jobs), "有效且已重放")
    if args.index:
        index = verified_index(cases, inputs)
        triple.write(
            ROOT / "verified.json", dict(data=index, fingerprint=d.fingerprint(index))
        )


if __name__ == "__main__":
    main()
