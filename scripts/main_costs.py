"""Reconcile the immutable 05/06 export and separate 13-case replay, offline only."""

import argparse
import csv
from collections import defaultdict
import json
from pathlib import Path
from agenteval import meter, store
from scripts import qwen_supplement
from scripts.main_review import prepare, load

# Historical local scenarios in Main八题-Token消耗核查.md and 续评核查.md, CNY per million.
RATES = {"deepseek": (4.5, 13.5), "kimi": (13, 68), "qwen": (0.8, 2)}
LABELS = {
    "deepseek": "DeepSeek V4 Pro",
    "kimi": "Kimi K3.1 Pro",
    "qwen": "Qwen Plus",
    "qwen_v2": "Qwen Plus 独立补评",
}


def calculate(source):
    root = store.home()
    _, _, models, _ = prepare(source, root)
    _, jobs, extra = qwen_supplement.evaluate(source)
    if extra.get("current") or set(extra["rows"]) != set(jobs):
        raise ValueError("补评未完成")
    seen = set()
    entries = []
    for model in RATES:
        for code, r in models[model].items():
            dest = root / "three-judges" / r["experiment"] / r["id"]
            old = load(dest / (model + ".json"))
            if any(old[k] != r[k] for k in ("rows", "config", "history")):
                raise ValueError("原始导出已不匹配")
            docs = load(dest / "manifest.json")["docs"]
            entries.extend(
                dict(series=model, submission=code, **part)
                for part in meter.ledger(r, docs, seen)
            )
            if model == "qwen" and code in qwen_supplement.EXPECTED:
                keys = qwen_supplement.EXPECTED[code]
                sub = dict(
                    config=extra["config"], rows={k: extra["rows"][k] for k in keys}
                )
                entries.extend(
                    dict(series="qwen_v2", submission=code, **part)
                    for part in meter.ledger(sub, docs, seen)
                )
    return entries, models


def report(source, dest):
    entries, models = calculate(source)
    dest.mkdir(parents=True, exist_ok=True)
    totals = {}
    lines = [
        "# Main 八题逐次调用核查",
        "",
        "仅统计 05、06 两批已冻结的 13 份交付。三位 Judge 各自独立，原协议与补评单列。未包含 Agent 做题费用。",
        "",
        "|评委|尝试次数|其中重试|无完整用量|已知输入 token|已知输出 token|无缓存情景估算（元）|",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    sections = []
    for k, label in LABELS.items():
        rates = RATES[k.split("_")[0]]
        subset = [v for v in entries if v["series"] == k]
        s = meter.summarize(subset, rates)
        totals[k] = dict(known_usage_scenario_rates=rates, **s)
        lines.append(
            f"|{label}|{s['calls']}|{s['retried']}|{s['unknown']}|{s['prompt']:,}|{s['completion']:,}|{s['estimated_cny']:.2f}|"
        )
        parts = defaultdict(list)
        for v in subset:
            parts[v["submission"]].append(v)
        sections.extend(
            [
                "",
                "## " + label,
                "",
                f"每百万 token 的历史假设为输入 {rates[0]} 元、输出 {rates[1]} 元。{s['cache_read_provided']} 次有缓存读取记录，{s['cache_write_provided']} 次有缓存写入记录。",
                "",
                "|交付|尝试|用量不详|已知输入|已知输出|情景估算（元）|",
                "|---|---:|---:|---:|---:|---:|",
            ]
        )
        for code, events in sorted(
            parts.items(), key=lambda pair: -sum(x["prompt"] or 0 for x in pair[1])
        ):
            v = meter.summarize(events, rates)
            task = models["qwen"][code]
            sections.append(
                f"|{task['title']} · {task['agent'].upper()}|{v['calls']}|{v['unknown']}|{v['prompt']:,}|{v['completion']:,}|{v['estimated_cny']:.2f}|"
            )
    lines.extend(
        [
            "",
            "按评分项、历次重试和每次请求顺序追溯。重试已包含在尝试次数中。归档与本地结果重合时只计算一次。旧版缺失用量的请求记为未知，没有按零计费，也没有用平均值替代。HTTP 被拒绝或网络中断的尝试未必实际扣费。",
            "",
            "估算只用于对照用量。价格沿用[批次用量核查](../Main八题-Token消耗核查.md)和[续评核查](../Main八题三方独立评分/续评核查.md)的历史情景，按已记录的输入和输出计算。未核对当前单价、账户账单、时段优惠或缓存折扣。13 项补评另用新版请求，不能覆盖原版判定。",
            "",
        ]
    )
    lines.extend(sections)
    (dest / "04-逐次调用与用量核查.md").write_text("\n".join(lines) + "\n", "utf8")
    (dest / "04-分模型用量.json").write_text(
        json.dumps(totals, ensure_ascii=False, indent=2) + "\n", "utf8"
    )
    with (dest / "04-逐次请求.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(entries[0]))
        w.writeheader()
        w.writerows(entries)
    return totals


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("source", type=Path)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    for key, total in report(args.source, args.out).items():
        print(key, total["calls"], total["unknown"], total["estimated_cny"])
