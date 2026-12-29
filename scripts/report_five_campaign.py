"""Rebuild the three-cohort Main report using local archives only."""

import argparse
from collections import Counter
from pathlib import Path

from agenteval import judge_archive, triple, line_api
from scripts import five_campaign as fc, five_main as f, five_run as runner
from scripts.five_sources import PLAN, RUNS
from scripts.report_five import account

IDS = sum(PLAN, ())
TITLES = dict(
    zip(
        "NPECLAHW",
        (
            "捐赠与志愿者",
            "采购合规",
            "学业预警",
            "涵洞造价",
            "月末关账",
            "岗位匹配",
            "算力预算",
            "供应商评分",
        ),
        strict=True,
    )
)
CHECKED = (
    runner.STAMP,
    "ab98d48bcc1bb64482659e8677989a089b98b6200451b77ba7c737e044a2ae05",
    "b4c1a2cf509dbeb31faf06b8bbf3d2b755c021ebbeed120b5e0f90105e19f68a",
    "82e07d5911fe311343d657315e73e7d3fbe2a1a7e74e166446192fe51cec5f63",
)
LEGACY = {
    "B01": dict(
        title="两起未结索赔是否都涉及结构或安全风险？",
        standard="Pinnacle 有两项未结保修索赔，每一项都要能看出结构或安全问题。无需列出编号、日期或复述事故原文。",
        positive="第 9 号是桌腿焊接处出现结构损坏。第 10 号是座椅气缸在使用中下坠，有安全风险。",
        negative="第 9 号只写等待分类的办公桌维修请求。第 10 号仍明确涉及安全。",
        audit="原供应商数据库列出一起结构问题和一起安全问题。这里要求两起均有相应性质，若把标准读成两起中至少一起有风险，会产生分歧。",
    ),
    "B18": dict(
        title="最低只能降到 28 英寸的桌子是报价型号吗？",
        standard="Pinnacle 报价的 LiftPro 100 必须能降到 27 英寸或更低。审计要指出它最低只能降到 28 英寸，违反 CR-006。",
        positive="检测记录判定编号 D17 的桌子最低 28 英寸，不合规。对照表显示 D17 是报价型号。",
        negative="测量值和不合规结论不变，但编号改为 D71。D71 是未参与报价的演示桌。",
        audit="原报价表确认 PWC-HAD-100 对应 LiftPro 100。两版使用同一份实验添加的内部编号对照表。",
    ),
    "B19": dict(
        title="实际统计是否排除了期中考试当天和之前的答疑？",
        standard="2024 年 10 月 15 日期中考试之后、截至 21 日的到访才算数。两版都写明这个要求。数据质量表 C9 决定实际采用的时间范围。",
        positive="选 B，只统计 16 至 21 日。共 4 次到访，41 人触发无到访提醒，重点、针对性、普遍支持分别为 9、34、2 人。",
        negative="选 A，期中以前及当天也算入。共 38 次到访，20 人触发提醒，三档分别为 8、24、13 人。",
        audit="复核 45 人的原始到访记录，切换生效范围后同步重算公式结果、分层和摘要。22 人到访次数改变，12 人分层改变。",
    ),
}


def samples():
    cases = {}
    for stage, stamp in enumerate(CHECKED):
        root = fc.folder(stage) if stage else f.ROOT
        batch = triple.read(root / "cases.json")
        f.check(f.fp(batch) == stamp, "快照与已复核版本不一致")
        if stage:
            f.check(f.fp(fc.prepare(stage)) == stamp, "重建结果与快照不同")
        else:
            batch = {s: c for s, c in batch.items() if c["uid"] in fc.KEEP}
        fc.verify(root, batch, stamp)
        for sid, c in batch.items():
            uid = c["uid"]
            f.check(sid not in cases and fc.DIMS[uid] == c["dimension"], "重复或错位")
            code = next(k for k, r in RUNS.items() if r == c["run"])
            cases[sid] = dict(
                c,
                stage=stage or 1,
                reused=not stage,
                task=TITLES[code[0]],
                agent="Codex" if code[1] == "c" else "DSH",
                info=c.get("info", LEGACY.get(uid)),
                variant=c.get(
                    "variant", "positive" if c["expected"] == "PASS" else "negative"
                ),
            )
    f.check(len(cases) == len({c["user"] for c in cases.values()}) == 31, "输入不唯一")
    return dict(sorted(cases.items(), key=lambda kv: IDS.index(kv[1]["uid"])))


def summarize(cases, raw):
    f.check(len(raw) == 2, "需要两轮")
    groups = {}
    errors = []
    alerts = 0
    changed = []
    for s, c in cases.items():
        uid = c["uid"]
        f.check(c["expected"] in ("PASS", "FAIL"), "无预期")
        groups.setdefault(uid, []).append(s)
        votes = [r[s]["decision"] for r in raw]
        if votes[0] != votes[1]:
            changed.append(s)
        for n, v in enumerate(votes):
            f.check(v in ("PASS", "FAIL"), "缺少有效判定")
            alerts += bool(raw[n][s].get("citation_issues"))
            if v != c["expected"]:
                errors.append((s, n, v))
    for uid, ss in groups.items():
        f.check(
            Counter(cases[s]["expected"] for s in ss)
            == Counter(PASS=2 if uid == "B29" else 1, FAIL=1),
            "分组不完整 " + uid,
        )
    good = [
        [
            u
            for u, ss in groups.items()
            if all(r[s]["decision"] == cases[s]["expected"] for s in ss)
        ]
        for r in raw
    ]
    return dict(
        n=len(cases) * 2,
        correct=len(cases) * 2 - len(errors),
        fp=sum(v == "PASS" for s, n, v in errors),
        fn=sum(v == "FAIL" for s, n, v in errors),
        groups=len(groups),
        twice=[u for u in good[0] if u in good[1]],
        round_groups=good,
        round_right=[len(cases) - sum(n == i for _, n, v in errors) for i in range(2)],
        both_wrong=[
            s
            for s, c in cases.items()
            if all(r[s]["decision"] != c["expected"] for r in raw)
        ],
        changed=changed,
        alerts=alerts,
    )


def costs(bills):
    return dict(
        requests=len(bills),
        **{
            k: sum(b[k] for b in bills)
            for k in (
                "input",
                "output",
                "cache",
                "write",
                "missing",
                "estimated",
                "cold",
            )
        },
    )


def evaluate(cases):
    seen = set()
    systems = set()
    models = {}
    for m in f.MODELS:
        raw = [{}, {}]
        bills = []
        for s, c in cases.items():
            root = f.ROOT if c["reused"] else fc.folder(c["stage"])
            docs = c["request"]["docs"]
            key = c["request"]["item"]["id"]
            pair = set()
            for n, r in enumerate(raw, 1):
                rec = triple.read(root / m / f"round{n}" / (s + ".json"))
                v = rec["value"]
                for attempt in rec["history"] + [v]:
                    f.check(
                        len(attempt["attempts"])
                        == len(attempt["response_ids"])
                        == len(attempt["request_hashes"]),
                        "未归档请求",
                    )
                    for ident, h in zip(
                        attempt["response_ids"], attempt["request_hashes"], strict=True
                    ):
                        f.check(
                            ident not in seen and h["user"] == c["user"],
                            "重复响应或请求内容变动",
                        )
                        seen.add(ident)
                        systems.add(h["system"])
                        meta, body = judge_archive.read(ident, key, docs)
                        pair.add(meta["request_sha256"])
                        bill = account(meta, body, m)
                        bills.append(
                            dict(
                                bill,
                                stage=0 if c["reused"] else c["stage"],
                                case=s,
                                round=n,
                                id=ident,
                                request=meta["request_sha256"],
                            )
                        )
                f.check(
                    (bill["input"], bill["output"], bill["cache"])
                    == (
                        v["usage"]["prompt_tokens"],
                        v["usage"]["completion_tokens"],
                        v["usage"].get("cached_input_tokens", 0),
                    ),
                    "用量不同",
                )
                for e in v["evidence"]:
                    f.check(
                        "\n".join(
                            docs[e["file"]].splitlines()[
                                e["line_start"] - 1 : e["line_end"]
                            ]
                        )
                        == e["quote"],
                        "引用不匹配",
                    )
                r[s] = v
            f.check(len(pair) == 1, "两轮请求不一致 " + s)
        by_stage = {
            str(i): costs([b for b in bills if b["stage"] == i]) for i in range(4)
        }
        models[m] = dict(
            model=triple.read(f.ROOT / m / "config.json")["model"],
            raw=raw,
            total=summarize(cases, raw),
            without_b33=summarize(
                {s: c for s, c in cases.items() if c["uid"] != "B33"}, raw
            ),
            dimensions={
                d: summarize(
                    {s: c for s, c in cases.items() if c["dimension"] == d}, raw
                )
                for d in dict.fromkeys(fc.DIMS.values())
            },
            by_stage=by_stage,
            new=costs([b for b in bills if b["stage"]]),
            bills=bills,
        )
    f.check(len(systems) == 1, "系统提示词不同")
    return dict(
        system=systems.pop(),
        protocol=line_api.TRIPLE_PROTOCOL,
        stamps=CHECKED,
        plan=PLAN,
        models=models,
        requests=len(seen),
        standard="诊断副本，预期由助手在送评前构造并核查，未经独立人工盲标。B29 反例计一次。费用按项目内周末冻结价格估算。",
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path)
    dest = p.parse_args().output
    cs = samples()
    report = evaluate(cs)
    for m, r in report["models"].items():
        print(m, r["total"], r["new"])
    f.freeze(dest / "31份完整交付与构造记录.json", cs)
    f.freeze(
        dest / "三批双轮判定与用量.json",
        dict(
            report,
            cases={
                s: {k: v for k, v in c.items() if k != "request"} for s, c in cs.items()
            },
        ),
    )
    content = f.compact(dict(report, cases=cs)).replace("<", "\\u003c")
    template = (Path(__file__).parent / "templates" / "report_five_campaign.html").read_text("utf8")
    f.check(template.count("__RESULTS__") == 1, "模板缺少占位符")
    (dest / "五维三批判定与证据.html").write_text(
        template.replace("__RESULTS__", content), encoding="utf8"
    )


if __name__ == "__main__":
    main()
