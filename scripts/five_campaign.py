"""Offline preparation and verification of the Main five-dimension follow-up."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import random

from agenteval import benchmark, diagnostic_runs as api, line_api, triple
from scripts import five_main as f, five_run as runner, five_revised
from scripts.five_sources import PLAN, original
from scripts.judge_ab import digest

ROOT = f.ROOT.parent / "main-five-v2"
NEW = (("B09", "B29"), PLAN[1], PLAN[2])
KEEP = ("B01", "B18", "B19")
DIMS = {u: f.REFS[PLAN[0][i]][0] for stage in PLAN for i, u in enumerate(stage)}
check = f.check


def variants(uid, docs, source):
    if uid == "B09":
        return five_revised.conflicts(docs, source)
    if uid == "B29":
        return five_revised.monitoring(docs, source)
    if uid in ("B47", "B30", "B11"):
        from scripts import five_formulas as suite
    elif uid in ("B06", "B44", "B12"):
        from scripts import five_checks as suite
    else:
        from scripts import five_semantic as suite
    pos, neg, info = suite.build(uid, docs, source)
    return {"positive": pos, "negative": neg}, info


def prepare(stage):
    cases = {}
    check(stage in (1, 2, 3), "批次编号")
    for uid in NEW[stage - 1]:
        docs, source, spec = original(uid)
        before = benchmark.digest(docs)
        versions, info = variants(uid, docs, source)
        check(before == benchmark.digest(docs) and uid not in KEEP, "原文被改写")
        check(
            all(
                info[k] for k in ("title", "standard", "positive", "negative", "audit")
            ),
            uid,
        )
        neg = versions.get("negative", versions.get("unresolved"))
        delta = f.delta(next(iter(versions.values())), neg)
        check(bool(delta), "无差异")
        for tag, v in versions.items():
            if uid in ("B09", "B29"):
                expected = {"1": [16 if uid == "B09" else 473]}
                check(
                    delta == expected and (v == neg or f.delta(v, neg) == expected), uid
                )
            req = dict(spec, docs=v)
            payload = f.payload(req)
            check(
                list(payload)
                == ["question", "submissions", "group", "criterion", "criterion_id"],
                "泄漏",
            )
            check(len(payload["submissions"]) == len(docs), "附件数量")
            for j, x in enumerate(v.values()):
                check(
                    payload["submissions"][f"file-{j}"].splitlines()
                    == [f"{j}:{n}|{s}" for n, s in enumerate(x.splitlines(), 1)],
                    "全文行号",
                )
            sid = f.fp([uid, v])[:16]
            cases[sid] = dict(
                uid=uid,
                run=source.parent.name,
                dimension=DIMS[uid],
                variant=tag,
                expected="FAIL" if v == neg else "PASS",
                source=before,
                modified=f.delta(docs, v),
                delta=delta,
                info=info,
                request=req,
                user=digest(json.dumps(payload, ensure_ascii=False)),
            )
    check(
        len(cases) == (5 if stage == 1 else 10)
        and len({v["user"] for v in cases.values()}) == len(cases),
        "样本重复",
    )
    return cases


def order(cases, rnd):
    if len(cases) == 5:
        seq = ["literal", "unresolved", "equivalent", "confirmed", "negative"]
        ids = [
            next(s for s, c in cases.items() if c["variant"] == name) for name in seq
        ]
    else:
        rng = random.Random(122615)
        us = list(dict.fromkeys(c["uid"] for c in cases.values()))
        rng.shuffle(us)
        flags = {u: rng.randrange(2) for u in us}
        ids = [
            next(
                s
                for s, c in cases.items()
                if c["uid"] == u and (c["expected"] == "PASS") == bool(flags[u] ^ b)
            )
            for b in (0, 1)
            for u in us
        ]
    check(set(ids) == set(cases) and len(ids) == len(cases), "轮次清单不完整")
    return ids if rnd == 1 else ids[::-1]


def verify(root, cases, stamp):
    ids = set()
    for model in f.MODELS:
        cfg = triple.read(root / model / "config.json")
        check(
            cfg and cfg == triple.read(f.ROOT / model / "config.json"),
            "与初始设置不符 " + model,
        )
        for n in (1, 2):
            for sid, c in cases.items():
                r = triple.read(root / model / f"round{n}" / (sid + ".json"))
                check(
                    r
                    and not r["current"]
                    and (r["stamp"], r["model"], r["case"], r["round"])
                    == (stamp, model, sid, n),
                    f"{model} {sid} 未完成",
                )
                v = r["value"]
                check(
                    v["decision"] in ("PASS", "FAIL")
                    and v["response_model"] == cfg["model"],
                    "待人工核查 " + sid,
                )
                runner.replay(v, c, cfg)
                for t in r["history"] + [v]:
                    for ident in t.get("response_ids", []):
                        check(ident not in ids, "重复响应")
                        ids.add(ident)
    return len(ids)


def folder(stage):
    return ROOT / ("stage" + str(stage))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", type=int, choices=(1, 2, 3))
    parser.add_argument("--run", metavar="REVIEWED_SHA256")
    parser.add_argument("--verify", action="store_true")
    a = parser.parse_args()
    cases = prepare(a.stage)
    stamp = f.fp(cases)
    root = folder(a.stage)
    print("stage", a.stage, "sha256", stamp, "cases", len(cases), flush=True)
    for n in (1, 2):
        order(cases, n)
    if a.run:
        check(a.run == stamp, "复核版本不匹配")
        if a.stage > 1:
            prior = folder(a.stage - 1)
            frozen = triple.read(prior / "cases.json")
            check(bool(frozen), "前一批未执行")
            verify(prior, frozen, f.fp(frozen))
        for model in f.MODELS:
            cfg = dict(api.config(model), triple_protocol=line_api.TRIPLE_PROTOCOL)
            check(
                cfg["ready"] and cfg == triple.read(f.ROOT / model / "config.json"),
                "模型未就绪或配置漂移 " + model,
            )
        f.freeze(root / "cases.json", cases)
        f.freeze(
            root / "review.json",
            dict(
                stage=a.stage,
                sha256=stamp,
                review="助手结合题目、冻结原文和原始附件核验，不是独立人工盲标。",
                rounds=2,
                models=list(f.MODELS),
            ),
        )
        with ThreadPoolExecutor(max_workers=3) as pool:
            futures = [
                pool.submit(runner.run, m, cases, root=root, stamp=stamp, order=order)
                for m in f.MODELS
            ]
            for job in futures:
                job.result()
    if a.run or a.verify:
        check(f.fp(triple.read(root / "cases.json")) == stamp, "输入变更")
        print("replayed", verify(root, cases, stamp))


if __name__ == "__main__":
    main()
