"""Metrics shared by the offline report and the interactive study."""

from collections import Counter, defaultdict

MODELS = ("DeepSeek", "Kimi", "Qwen")


def bucket(values, key):
    result = defaultdict(list)
    for v in values:
        result[key(v)].append(v)
    return result


def check_inputs(audit, review):
    if not audit or not review:
        raise ValueError("需要完整的合并核查和 22 条人工复审归档")
    rows = audit["rows"]
    criteria = audit["criteria"]
    if not (
        len(rows)
        == len({r["id"] for r in rows})
        == len({(r["judge"], r["code"], r["round"]) for r in rows})
        == 813
        and {r["key"] for r in rows} == set(criteria)
        and len(criteria) == 109
        and len({k.split(".")[0] for k in criteria}) == 17
        and Counter(r["judge"] for r in rows)
        == dict(zip(MODELS, (272, 272, 269), strict=True))
        and Counter(r["source"] for r in rows) == {"原件": 447, "副本": 366}
        and {r["id"] for r in audit["missing"]} == {"P02q2", "P12q2", "P16q1"}
        and all(
            r["hit"] == (r["actual"] == r["expected"])
            and bool(r["finding"]) == (r["grade"] in "!>~:-")
            and (r["grade"] != "+" or r["hit"])
            for r in rows
        )
    ):
        raise ValueError("判词范围、条件或分类不一致")


def measures(rows):
    hits = [r for r in rows if r["hit"]]
    grade = Counter(r["grade"] for r in rows)
    bad = [r for r in rows if r["finding"]]
    return dict(
        n=len(rows),
        hit=len(hits),
        valid=grade["+"],
        grade=grade,
        flagged=len(bad),
        hidden=sum(r["hit"] for r in bad),
        main=sum(r["grade"] == "!" for r in hits),
        reject=sum(r["expected"] == "FAIL" for r in rows),
        let_in=sum(not r["hit"] and r["expected"] == "FAIL" for r in rows),
        keep_out=sum(not r["hit"] and r["expected"] == "PASS" for r in rows),
    )


def pairs(rows):
    """Same copy, same model. A shared negative control is counted once."""
    groups = bucket(rows, lambda r: r["code"])
    if any(
        len(v) != 2
        or {r["round"] for r in v} != {1, 2}
        or len({(r["judge"], r["expected"], r["key"]) for r in v}) != 1
        for v in groups.values()
    ):
        raise ValueError("双轮副本错位")
    counts = Counter(sum(r["hit"] for r in v) for v in groups.values())
    return dict(
        n=len(groups),
        both=counts[2],
        switched=counts[1],
        neither=counts[0],
        supported=sum(all(r["grade"] == "+" for r in v) for v in groups.values()),
    )


def agreement(rows):
    rounds = bucket(rows, lambda r: (r["code"], r["round"]))
    full = [v for v in rounds.values() if {r["judge"] for r in v} == set(MODELS)]
    if any(
        len(v) != 3 or len({(r["expected"], r["key"]) for r in v}) != 1 for v in full
    ):
        raise ValueError("三方比较未对齐")
    hits = [v for v in full if all(r["hit"] for r in v)]
    return dict(
        n=len(full),
        hit=len(hits),
        miss=sum(not any(r["hit"] for r in v) for v in full),
        some=sum(any(r["finding"] for r in v) for v in hits),
        every=sum(all(r["finding"] for r in v) for v in hits),
    )


# Every example points to lines of the copy actually submitted. Include excerpt
# lines and cited lines, which are independently stored in the frozen audit.
EXAMPLES = {
    "30O": ("H.05.02", "4.39"),
    "30P": ("H.05.02", "4.39"),
    "30F": ("H.05.02", "4.35 4.36 4.39 4.43"),
    "29P": ("E.04.03", "1.473"),
    "29E": ("E.04.03", "1.473"),
    "29F": ("E.04.03", "1.473"),
    "early-VH01": ("S.09.02", "2.19 2.43"),
    "early-VH02": ("S.09.02", "2.43"),
    "early-H21": ("G.10.02", "0.8 0.10"),
    "33O": ("N.01.03", "1.103"),
    "33P": ("N.01.03", "1.103"),
    "33F": ("N.01.03", "1.103"),
    "39O": ("C.03.02", "1.135 1.56 1.57"),
    "35O": ("H.01.03", "1.80 1.87 1.88 1.89"),
}


def examples(audit):
    by_code = bucket(audit["rows"], lambda r: r["code"])
    result = {}
    for code, (key, locs) in EXAMPLES.items():
        case, replies = audit["cases"][code], by_code[code]
        lines = {a: b for e in case["excerpt"] for a, b in e["lines"]}
        for r in replies:
            for a, b in r["refs"]:
                if a in locs.split() and lines.setdefault(a, b) != b:
                    raise ValueError("同一版本的证据不一致 " + code + " " + a)
        if (
            {r["key"] for r in replies} != {key}
            or len(replies) != (3 if code.endswith("O") else 6)
            or any(not lines.get(a) for a in locs.split())
        ):
            raise ValueError("案例证据不完整 " + code)
        result[code] = [[a, lines[a]] for a in locs.split()]
    return result


def research(audit, review):
    """Counts and exact drill-down membership use the same units as the report."""
    check_inputs(audit, review)
    rows = audit["rows"]
    copies = [r for r in rows if r["source"] == "副本"]
    summaries = {m: pairs([r for r in copies if r["judge"] == m]) for m in MODELS}
    repeat = bucket([r for r in copies if r["judge"] == "Qwen"], lambda r: r["code"])
    full = bucket(rows, lambda r: (r["code"], r["round"]))
    together = [part for part in full.values() if len(part) == 3]
    matched = [
        s for s in together if all(r["hit"] for r in s) and any(r["finding"] for r in s)
    ]
    missed = [s for s in together if not any(r["hit"] for r in s)]
    flagged = [s for s in repeat.values() if not any(r["hit"] for r in s)]
    retained = [k for k, g in audit["criteria"].items() if g["status"] == "复核后列入"]
    clean = sorted(set(retained) - {r["key"] for r in rows if not r["hit"]})

    def ids(groups):
        return [r["id"] for group in groups for r in group]

    return dict(
        decisions=measures(rows),
        pairs=summaries,
        agreement=agreement(rows),
        reviewed=len(retained),
        subsets=dict(
            repeated=ids(flagged),
            unanimous=ids(matched),
            missed=ids(missed),
            standards=clean,
        ),
    )


def reference_profile(audit):
    """One reference per submission/condition, not one per response."""
    rows = audit["rows"]
    by_case = bucket(rows, lambda r: r["code"])
    origins = dict(原件=Counter(), 副本=Counter())
    first = []
    for group in by_case.values():
        facts = {(r["source"], r["key"], r["expected"], r["origin"]) for r in group}
        if len(facts) != 1:
            raise ValueError("参考来源、条件或标签不一致")
        source, _, _, origin = facts.pop()
        origins[source][origin] += 1
        if source == "原件" and origin in {"人工盲评", "人工原判"}:
            same = [r for r in group if r["round"] == 1]
            if len(same) == 3 and {r["judge"] for r in same} == set(MODELS):
                first.extend(same)
    return dict(
        origins=origins,
        direct=sum(bool(r.get("human")) for r in rows),
        comparable={
            model: measures([r for r in first if r["judge"] == model])
            for model in MODELS
        },
        replies=[r["id"] for r in first],
    )


def reliability_panel(audit):
    """Recover the existing 61-copy heatmap from the identical archived votes."""
    samples = []
    copies = [r for r in audit["rows"] if r["source"] == "副本"]
    for code, votes in bucket(copies, lambda r: r["code"]).items():
        case = audit["cases"][code]
        r = votes[0]
        g = audit["criteria"][r["key"]]
        samples.append(
            dict(
                uid=case.get("sample", r["uid"]),
                kind="五维",
                key=r["key"],
                dim=g["dim"],
                title=g["title"],
                expected=r["expected"],
                variant=case["version"],
                referenceReview=bool(case.get("referenceReview")),
                votes={
                    model: [
                        dict(decision=v["actual"], citation_issues=v["issues"])
                        for v in sorted(votes, key=lambda x: x["round"])
                        if v["judge"] == model
                    ]
                    for model in MODELS
                },
            )
        )
    stats = {}
    for m in MODELS:
        part = [r for r in copies if r["judge"] == m]
        p = pairs(part)
        s = measures(part)
        groups = bucket(part, lambda r: r["key"])
        stats[m] = dict(
            n=s["n"],
            ok=s["hit"],
            fp=s["let_in"],
            fn=s["keep_out"],
            stable=p["both"] + p["neither"],
            wrong=p["neither"],
            changed=p["switched"],
            paired=p["n"],
            groups=len(groups),
            perfect=sum(all(r["hit"] for r in rs) for rs in groups.values()),
        )
    return dict(samples=samples, stats=stats)
