"""Offline acceptance and export for the frozen Judge diagnostics pilot."""

import argparse
from collections import Counter
from pathlib import Path
import json

from agenteval import diagnostics as d, diagnostic_runs as runs
from scripts.judge_ab import digest
from scripts.report_judge_ab import messages

EXPECTED = {
    ("dev", "kimi"): [(19, 9), (20, 10)],
    ("dev", "qwen"): [(13, 3), (13, 3)],
    ("holdout", "kimi"): [(10, 5), (10, 5)],
    ("holdout", "qwen"): [(6, 1), (6, 1)],
}


def check(ok, detail):
    if not ok:
        raise ValueError(detail)


def validate(rows, cases):
    check(set(rows) == set(cases), "判定与样本有缺失或多余记录")
    for k, s in cases.items():
        v = rows[k]
        state = d.inspect(s, v)
        check(
            state["decision"] in d.DECISIONS and "引文无效" not in state["flags"],
            k + " 判定或引文异常",
        )


def verify_history(cases):
    check(
        len(cases) == 30
        and len(d.PAIRS) == 15
        and len({s["criterion"][0] for s in cases.values()}) == 9,
        "主样本范围不符",
    )
    check(
        sorted(Counter(s["dimension"] for s in cases.values()).values()) == [6] * 5,
        "维度分布不符",
    )
    data = {}
    for (split, m), expected in EXPECTED.items():
        sub = {k: s for k, s in cases.items() if s["split"] == split}
        bundle = d.history_bundle(m, split)
        variants = bundle["variants"]
        scores = {}
        for v, expected_values in zip("AB", expected):
            rows = variants[v]
            validate(rows, sub)
            c = d.summarize(sub, rows)
            check(
                (c["correct"], c["both"]) == expected_values, f"{m} {split} {v} 未复现"
            )
            if split == "holdout" and m == "qwen":
                check(
                    (c["false_fail"], c["false_pass"]) == (4, 0),
                    "新样本误拒或误放数量不符",
                )
                if v == "B":
                    check(
                        d.inspect(sub["N03"], rows["N03"])["conflict"], "N03 未提示冲突"
                    )
            scores[v] = dict(
                c, tokens=sum(r["usage"]["total_tokens"] for r in rows.values())
            )
        delta = d.changes(sub, variants["A"], variants["B"])
        check(
            delta.get("修复", []) == (["H12"] if (split, m) == ("dev", "kimi") else [])
            and not delta.get("退步"),
            "A/B 变化不符",
        )
        data.setdefault(split, {})[m] = dict(bundle, metrics=scores, delta=delta)
    context = d.history_bundle("qwen", "context")
    probes = context["variants"]["A"]
    validate(
        probes,
        {
            mode + "-" + k: cases[k]
            for mode in ("full", "task", "group", "neither")
            for k in ("N09", "N10", "N03", "N04")
        },
    )
    check(
        {k for k, r in probes.items() if r["decision"] == "PASS"}
        == {"task-N09", "group-N09", "neither-N09"}
        and all(r["decision"] in ("PASS", "FAIL") for r in probes.values()),
        "背景对照变化",
    )
    repeat = d.history_bundle("kimi", "repeat")
    for v, expected in zip("BA", ("FAIL", "PASS")):
        rows = repeat["variants"][v]
        validate(rows, {"H12": cases["H12"]})
        check(rows["H12"]["decision"] == expected, "反序补测变化")
    return dict(labels="preset", cases=cases, main=data, context=context, repeat=repeat)


def trials(cases, ids):
    records = []
    for rid in ids:
        r = runs.get(rid)
        st = r["stamp"]
        subset = {k: cases[k] for k in d.PAIRS[st["pair"]]}
        check(
            r["state"] == "finished" and st["corpus"] == d.fingerprint(subset),
            rid + " 未完成或样本变化",
        )
        validate(r["rows"], subset)
        for k, s in subset.items():
            prompt, user = messages(s)
            check(
                st["inputs"][k] == s["input_hash"]
                and st["system_hash"] == d.fingerprint(prompt),
                "试跑版本不匹配",
            )
            v = r["rows"][k]
            check(
                v["request_hashes"][0] == dict(system=digest(prompt), user=digest(user))
                and v["response_model"].startswith(st["config"]["model"]),
                "试跑请求与模型不匹配",
            )
        records.append(
            dict(
                id=rid,
                model=st["model"],
                pair=st["pair"],
                inputs=st["inputs"],
                created=r["created"],
                rows={k: d.public_verdict(v) for k, v in r["rows"].items()},
            )
        )
    return records


def checklist(data):
    # Group by condition. Keep the evidence pointers so that each flag is traceable.
    cases = data["cases"]
    out = [
        [
            "优先级",
            "条件",
            "样本对",
            "维度",
            "复核问题",
            "对照结果",
            "预设核查行未覆盖",
            "人工归因",
            "复核依据",
        ]
    ]
    for pid, pair in d.PAIRS.items():
        s = cases[pair[0]]
        reasons = []
        coverage = []
        for model, run in data["main"][s["split"]].items():
            for v, rows in run["variants"].items():
                for k in pair:
                    state = d.inspect(cases[k], rows[k])
                    flags = [
                        tag
                        for tag in state["flags"]
                        if tag not in ("缺核查行", "口径待核")
                    ]
                    ref = f"{k} {d.MODELS[model]} {v}"
                    if flags:
                        reasons.append(ref + " " + "、".join(flags))
                    if state["missing"]:
                        coverage.append(ref + " " + ",".join(state["missing"]))
        if d.DISPUTABLE.intersection(pair):
            reasons.append("样本预期口径待核")
        if not (reasons or coverage):
            continue
        priority = (
            1
            if any(x in " ".join(reasons) for x in ("理由冲突", "口径待核", "Kimi"))
            else 2
            if reasons
            else 3
        )
        out.append(
            [
                priority,
                pid,
                " / ".join(pair),
                s["dimension"],
                s["name"],
                "；".join(reasons),
                "；".join(coverage),
                "",
                "",
            ]
        )
    return d.csv_file([out[0]] + sorted(out[1:]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--trial", action="append", default=[], help="已有试跑 ID，可多次指定"
    )
    parser.add_argument("--out", type=Path, help="仅导出本地数据，不调用模型")
    args = parser.parse_args()
    cases = d.samples()
    data = verify_history(cases)
    data["trials"] = trials(cases, args.trial)
    for split, models in data["main"].items():
        for model, r in models.items():
            print(
                split,
                model,
                [
                    (v, c["correct"], c["both"], c["tokens"])
                    for v, c in r["metrics"].items()
                ],
            )
    print("主判定 120，独立探索 18，另验收试跑批次", len(data["trials"]))
    if args.out:
        args.out.mkdir(parents=True, exist_ok=True)
        (args.out / "诊断结果.json").write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf8"
        )
        (args.out / "异常复核清单.csv").write_bytes(checklist(data))


if __name__ == "__main__":
    main()
