"""Build a standalone, anonymous human-label form from four frozen submissions."""

import argparse
import hashlib
import json
import random
from pathlib import Path
from agenteval import scoring
from agenteval.store import Store
from agenteval.calibration import CATEGORIES

# Stratified before human labeling. Two questions per stratum per submission.
PLAN = {
    "Bc": ("01.01 01.03", "07.03 02.01", "09.03 08.04"),
    "Bd": ("01.02 06.03", "06.02 07.01", "04.02 05.02"),
    "Gc": ("01.01 10.01", "06.01 03.01", "10.02 11.02"),
    "Gd": ("01.02 09.02", "07.02 06.03", "11.01 08.04"),
}


def samples(db, eid):
    cases = []
    cells = {r["task"] + r["agent"][0]: r for r in db.runs(eid) if r["attempt"] == 1}
    if not set(PLAN).issubset(cells):
        raise ValueError("当前固定盲标方案需要两个系统各自的银行对账与拨款分析交付")
    for tag, strata in PLAN.items():
        row = cells[tag]
        if (
            row["state"] != "succeeded"
            or row["mode"] == "demo"
            or json.loads(row["warnings"])
        ):
            raise ValueError("需要真实、完整可读的交付")
        task = db.task(row["id"])
        docs = db.docs(row["id"])
        text = "\n\n".join(f"【材料 {i}】\n{v}" for i, v in enumerate(docs.values(), 1))
        for category, keys in zip(CATEGORIES, strata):
            for suffix in keys.split():
                key = tag[0] + "." + suffix
                item = scoring.criteria(task)[key]
                group = next(g for g in task["groups"] if item in g["items"])
                cases.append(
                    dict(
                        criterion_id=key,
                        category=category,
                        text=text,
                        materials=list(docs.values()),
                        question=task["prompt"],
                        group=group["question"],
                        criterion=item["text"],
                        zh=item["zh"],
                        critical=key in {"B.01.03", "G.01.01", "G.01.02", "G.10.01"},
                    )
                )
    random.Random(20261222).shuffle(cases)
    return [dict(id=f"H{i:02d}", **row) for i, row in enumerate(cases, 1)]


def render(cases):
    data = json.dumps(cases, ensure_ascii=False, allow_nan=False).replace(
        "<", "\\u003c"
    )
    return (
        (Path(__file__).parent / "templates" / "blind.html")
        .read_text("utf8")
        .replace("__PACKET__", hashlib.sha256(data.encode()).hexdigest())
        .replace("__DATA__", data)
    )


def main():
    p = argparse.ArgumentParser()
    p.add_argument("experiment")
    p.add_argument("output", type=Path)
    args = p.parse_args()
    args.output.write_text(render(samples(Store(), args.experiment)), encoding="utf8")


if __name__ == "__main__":
    main()
