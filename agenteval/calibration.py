"""Two-round independent screening with stratified labels and critical counterexamples."""

from collections import Counter
from threading import Event
from . import benchmark, judge

CATEGORIES = ("numeric", "matching", "semantic")


def check(records):
    if (
        len(records) != 24
        or len({x["id"] for x in records}) != 24
        or Counter(r["category"] for r in records) != {k: 8 for k in CATEGORIES}
    ):
        raise ValueError("需要 24 条独立编号样例，三类各 8 条")
    if any(
        x["label"] not in {"PASS", "FAIL"} or type(x["critical"]) is not bool
        for x in records
    ):
        raise ValueError("参考标签或关键反例字段无效")
    if not any(x["label"] == "FAIL" and x["critical"] for x in records):
        raise ValueError("需要关键反例")
    for c in CATEGORIES:
        if {x["label"] for x in records if x["category"] == c} != {"PASS", "FAIL"}:
            raise ValueError("每类至少各有一条正例和反例")


def screen(records, a, b):
    check(records)
    if len(a) != 24 or len(b) != 24:
        raise ValueError("轮次不完整")
    labels = [r["label"] for r in records]
    hits = [sum(x == y for x, y in zip(labels, r)) for r in (a, b)]
    agree = sum(x == y and x in {"PASS", "FAIL"} for x, y in zip(a, b))
    bad = [
        r["id"]
        for r, x, y in zip(records, a, b)
        if r["critical"] and r["label"] == "FAIL" and "PASS" in {x, y}
    ]
    detail = []
    for category in CATEGORIES:
        indices = [i for i, r in enumerate(records) if r["category"] == category]
        for n, values in enumerate((a, b), 1):
            detail.append(
                dict(
                    category=category,
                    round=n,
                    correct=sum(values[i] == labels[i] for i in indices),
                    false_pass=sum(
                        labels[i] == "FAIL" and values[i] == "PASS" for i in indices
                    ),
                    false_fail=sum(
                        labels[i] == "PASS" and values[i] == "FAIL" for i in indices
                    ),
                    undecided=sum(values[i] not in {"PASS", "FAIL"} for i in indices),
                )
            )
    return dict(
        hits=hits,
        agreement=agree,
        critical_false_pass=bad,
        passed=min(*hits, agree) >= 22
        and not bad
        and "ERROR" not in a
        and "ERROR" not in b,
        detail=detail,
    )


def evaluate(records):
    check(records)
    if not judge.config()["ready"]:
        raise ValueError("Judge 未配置")
    tasks = benchmark.catalog()
    cases = {}
    for task in tasks.values():
        for group in task["groups"]:
            for item in group["items"]:
                cases[item["id"]] = (task, group, item)
    if any(
        x["criterion_id"] not in cases
        or not isinstance(x["text"], str)
        or not x["text"].strip()
        for x in records
    ):
        raise ValueError("缺少有效条件或样本文本")
    if len({(x["criterion_id"], x["text"].strip()) for x in records}) != 24:
        raise ValueError("存在重复样例")
    # Blind forms retain original document boundaries so Judge sees the same
    # line numbers as in production. The joined text is for the human reader.
    documents = {}
    for record in records:
        if "materials" in record:
            parts = record["materials"]
            if (
                not isinstance(parts, list)
                or not parts
                or not all(isinstance(v, str) for v in parts)
                or "\n\n".join(f"【材料 {i}】\n{v}" for i, v in enumerate(parts, 1))
                != record["text"]
            ):
                raise ValueError("样本正文与分件不符")
            documents[record["id"]] = {f"part-{i}": v for i, v in enumerate(parts)}
        else:
            documents[record["id"]] = {"memo": record["text"]}
    rounds = []

    halt = Event()
    tries = 0

    def one(x):
        return judge.ask(*cases[x["criterion_id"]], documents[x["id"]], halt=halt)

    for _ in range(2):
        result = []
        with judge.batch() as dispatch:
            for opinion in dispatch(one, records):
                result.append(opinion.get("suggestion", opinion["decision"]))
                tries += len(opinion.get("attempts", []))
        rounds.append(result)
    return dict(
        screen(records, *rounds),
        config=judge.config(),
        requests=tries,
        quota_exhausted=halt.is_set(),
        predictions=[
            {"id": r["id"], "labels": [a, b]} for r, a, b in zip(records, *rounds)
        ],
    )
