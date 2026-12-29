"""Check the public, aggregate Judge snapshot. Only --export reads private data."""

import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT = ROOT / "docs/results/coverage.csv"
ARCHIVE = ROOT / ".local/reading/combined-audit.json"
EARLY, LATER = "BDFGIMRST", "ACEHLNPW"
# Counts of valid votes, reference matches and matches with verified reasoning.
# Each model has three groups: originals, copies and the first-round subset.
EXPECTED = {
    "DeepSeek": ((150, 140, 131), (122, 113, 104), (82, 78, 75)),
    "Kimi": ((150, 132, 129), (122, 115, 110), (82, 75, 73)),
    "Qwen": ((147, 105, 76), (122, 80, 46), (82, 58, 42)),
}


class Row(NamedTuple):
    task: str
    judge: str
    source: str
    samples: int
    valid: int
    matched: int
    supported: int
    first_valid: int
    first_matched: int
    first_supported: int


def aggregate(data):
    from agenteval.audit_metrics import reference_profile

    if not data["revision"].get("merged"):
        raise ValueError("需要合并版核查归档")
    first = set(reference_profile(data)["replies"])
    groups = defaultdict(list)
    seen = set()
    for r in data["rows"]:
        vote = (r["code"], r["judge"], r["round"])
        if vote in seen or r["hit"] != (r["expected"] == r["actual"]):
            raise ValueError("判词重复或与参考标签不符")
        seen.add(vote)
        groups[r["key"].split(".")[0], r["judge"], r["source"]].append(r)

    def counts(votes):
        return (
            len(votes),
            sum(r["hit"] for r in votes),
            sum(r["grade"] == "+" for r in votes),
        )

    return [
        Row(
            *key,
            len({v["code"] for v in votes}),
            *counts(votes),
            *counts([v for v in votes if v["id"] in first]),
        )
        for key, votes in sorted(groups.items())
    ]


def load():
    with SNAPSHOT.open(encoding="utf-8-sig", newline="") as stream:
        rows = csv.reader(stream)
        if next(rows, []) != list(Row._fields):
            raise ValueError("快照字段不匹配")
        return [Row(*r[:3], *map(int, r[3:])) for r in rows]


def totals(rows, prefix=""):
    return tuple(
        sum(getattr(r, prefix + k) for r in rows)
        for k in ("valid", "matched", "supported")
    )


def check(rows):
    keys = {
        (t, m, s) for t in EARLY + LATER for m in EXPECTED for s in ("原件", "副本")
    }
    if len(rows) != len(keys) or {r[:3] for r in rows} != keys:
        raise ValueError("题目、评委或样本来源有重复或缺失")
    sizes = {}
    for r in rows:
        pair = (r.samples, r.first_valid)
        copy = r.source == "副本"
        missing = (
            {"F": 1, "T": 2}.get(r.task, 0) if r.judge == "Qwen" and not copy else 0
        )
        rounds = 2 if copy or r.task in EARLY else 1
        if not (
            sizes.setdefault((r.task, r.source), pair) == pair
            and r.valid == rounds * r.samples - missing
            and 0 <= r.supported <= r.matched <= r.valid
            and 0 <= r.first_supported <= r.first_matched <= r.first_valid <= r.samples
            and r.first_supported <= r.supported
            and r.first_matched <= r.matched
            and (r.first_valid == 0 if copy else r.first_valid > 0)
            and r.samples > 0
        ):
            raise ValueError(f"{r.task} {r.judge} {r.source} 分母或计数异常")
    for model, expected in EXPECTED.items():
        base = [r for r in rows if r.judge == model and r.source == "原件"]
        copies = [r for r in rows if r.judge == model and r.source == "副本"]
        if (
            sum(r.samples for r in base),
            sum(r.valid for r in copies if r.task in EARLY),
            sum(r.valid for r in copies if r.task in LATER),
        ) != (99, 60, 62):
            raise ValueError(f"{model} 原件抽样或副本批次不符")
        if (totals(base), totals(copies), totals(base, "first_")) != expected:
            raise ValueError(f"{model} 与冻结报告不符")


def main():
    parser = argparse.ArgumentParser(description="核验 17 题判词统计快照")
    parser.add_argument(
        "--export", action="store_true", help="从本机合并归档重新导出 CSV"
    )
    args = parser.parse_args()
    if args.export:
        if not ARCHIVE.is_file():
            parser.error("缺少本机合并核查归档，公开快照不变")
        rows = aggregate(json.loads(ARCHIVE.read_text("utf-8-sig")))
        check(rows)
        with SNAPSHOT.open("w", encoding="utf8", newline="") as stream:
            writer = csv.writer(stream, lineterminator="\n")
            writer.writerow(Row._fields)
            writer.writerows(rows)
    rows = load()
    check(rows)
    print("17 题 · 99 项原件 · 61 份副本 · 813 条有效判词")
    print("评委       有效 / 符合参考 / 依据也成立     人工初判首轮子集")
    for model in EXPECTED:
        group = [r for r in rows if r.judge == model]
        all_votes = " / ".join(map(str, totals(group)))
        first = " / ".join(map(str, totals(group, "first_")))
        print(f"{model:10} {all_votes:30} {first}")


if __name__ == "__main__":
    main()
