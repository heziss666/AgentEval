"""Summarize the existing review archives locally. No scoring or inference."""

import csv
from collections import Counter
from pathlib import Path

from agenteval import design_results, study
from agenteval.audit_review import FOLLOW_UP, review_criteria
from agenteval.audit_metrics import (
    MODELS,
    agreement,
    bucket,
    check_inputs,
    measures,
    pairs,
)

BASE = "http://127.0.0.1:8527/?audit="
OUT = study.CACHE / "判词复核/17题合并"
DOC = Path(__file__).resolve().parents[1] / "docs/audit17-reviewed.md"


def ratio(n, d):
    return f"{n}/{d}（{n / d:.1%}）" if d else "—"


def condition_rows(criteria, rows, records):
    index = bucket(rows, lambda r: r["key"])
    for key, g in sorted(criteria.items()):
        sample = index[key]
        review = records.get(key, {})
        risk = g["risk"] or {}
        yield {
            "题目": g["task"],
            "原子条件": key,
            "样本编号": g["uid"],
            "原始条件中文": g["cn"],
            "初筛": g["screening"],
            "人工原票": review.get("label", ""),
            "人工原话": review.get("reason", ""),
            "助手补判": g.get("followUp", ""),
            "当前状态": g["status"],
            "来源": g["reviewer"],
            "一级分类": risk.get("category", ""),
            "二级分类": risk.get("detail", ""),
            "核对意见": review.get("check", ""),
            "建议或疑点": g.get("proposal", "") if risk else "",
            "有效判词": len(sample),
            "偏离参考": sum(not r["hit"] for r in sample),
            "依据有问题": sum(bool(r["finding"]) for r in sample),
            "符合参考但依据有问题": sum(
                r["hit"] and bool(r["finding"]) for r in sample
            ),
            "判词与证据": BASE + "results&criterion=" + key,
        }


def report(audit, review):
    check_inputs(audit, review)
    rows = audit["rows"]
    criteria = review_criteria(audit["criteria"], review)
    cases = list(condition_rows(criteria, rows, review["records"]))
    judged = bucket(rows, lambda r: r["judge"])
    groups = [("全部", rows)] + [
        (s, [r for r in rows if r["source"] == s]) for s in ("原件", "副本")
    ]
    out = []
    add = out.append

    def table(cols, body):
        def line(values):
            add("|" + "|".join(map(str, values)) + "|")

        add("")
        line(cols)
        line(["---"] * len(cols))
        for v in body:
            line(v)
        add("")

    def link(k, section="results", label=None):
        return f"[{label or k}]({BASE}{section}&criterion={k})"

    add("# 17 题复审汇总")
    add(
        f"\n[判词核查]({BASE}results) · [评分条件分类]({BASE}rules) · [人工原票和助手补判]({BASE}rules&panel=human)\n"
    )
    add("## 先看三个可以反查的发现\n")
    m = measures(rows)
    a = agreement(rows)
    add(
        f"1. **只查偏离参考的判词，会漏掉 {m['hidden']}/{m['flagged']} 条依据问题。** "
        f"其中 {m['main']} 条把主要原因说错。{link('H.05.02', label='B30 预算反例')}六次都拒绝正确，"
        "但 DeepSeek 第二轮把公式写在标题 B17，Qwen 首轮查了另一方案 E17，次轮引用了不存在的公式。实际要查本地方案 C17 计算预备费时误把销售税计入基数。"
    )
    add(
        f"2. **即使三家都符合参考，仍值得抽查理由。** {a['hit']} 个这样的同版本同轮次位置中，有 {a['some']} 个至少一家依据有问题。"
        f"{link('S.09.02', label='名单排序正例 VH01')}的六条判词都没引用实际决定排序的第 43 行，不能据此推断评委没读过。"
    )
    add(
        "3. **三家一起偏离时，要回到条件原文。** "
        f"{link('G.10.02', label='拨款覆盖')}和{link('N.01.03', label='B33 身份标记反例')}都是六次误放。"
        "前者把笔数与受助者数量混在一起，或漏查受助者。后者保留指定标题、正文否认本人身份，照字面查标题有依据。后六条归入条件解释分歧。"
    )
    add(
        "\n抽查 17 道题的 109 条不同原子条件。原件 99 项，其中 48 项一轮、51 项两轮，共 447 条有效判词。"
        "实验副本 61 份，每家各判两轮，共 366 条。B29 共用反例只计一次。Qwen 的 P02、P12 第二轮和 P16 第一轮无有效判定，未计入。"
        "原件对照冻结参考，副本对照实验预设。样本经过定向选择、不同轮数权重不同，不能用来估计全题库错误率。\n"
    )
    add("## 一、符合参考和依据成立分别统计\n")
    add(
        "“误放”指参考拒绝而评委通过，“误拒”相反。两者只描述判定差异。依据成立要求判定符合参考，且事实、推理和必要证据经核查可支持结论。"
    )

    def model_rows():
        for source, part in groups:
            for model in MODELS:
                t = measures([r for r in part if r["judge"] == model])
                yield [
                    source,
                    model,
                    ratio(t["hit"], t["n"]),
                    ratio(t["let_in"], t["reject"]),
                    ratio(t["keep_out"], t["n"] - t["reject"]),
                    ratio(t["valid"], t["n"]),
                    ratio(t["hidden"], t["hit"]),
                    t["main"],
                ]

    table(
        [
            "来源",
            "评委",
            "符合参考",
            "误放 / 应拒",
            "误拒 / 应过",
            "符合且依据成立 / 有效",
            "依据有问题 / 符合参考",
            "其中主因错",
        ],
        model_rows(),
    )
    add("同一条判词只归入一种依据分类。以下按是否符合参考分行。")
    table(
        ["判定", "条数", *audit["quality"].values()],
        (
            [
                name,
                len(part),
                *(sum(r["grade"] == g for r in part) for g in audit["quality"]),
            ]
            for name, part in [
                ("符合", [r for r in rows if r["hit"]]),
                ("偏离", [r for r in rows if not r["hit"]]),
                ("全部", rows),
            ]
        ),
    )
    add(
        "128 条偏离中，44 条主要原因说错、49 条推理有误、2 条证据不足，另有 32 条条件解释分歧、1 条待核实。"
        "3 条待核实都来自 B44 原始交付，其中两条符合参考。人工认可要求指出三处错误，并未重新判定原件只列差异和建议调查是否足够。\n"
    )
    table(
        ["评委", "判定", *audit["quality"].values()],
        (
            [
                model,
                label,
                *(
                    sum(r["hit"] == hit and r["grade"] == g for r in judged[model])
                    for g in audit["quality"]
                ),
            ]
            for model in MODELS
            for hit, label in ((True, "符合"), (False, "偏离"))
        ),
    )
    add("## 二、评委主要问题的分类\n")
    add(
        "下表按问题发生在哪一步分类，和上表的严重程度是同一批记录。每格为问题数，括号内为其中偏离参考的条数。"
    )
    issues = [r for r in rows if r["finding"]]

    def breakdown():
        for name, part in sorted(
            bucket(issues, lambda r: r["finding"]["category"]).items(),
            key=lambda kv: -len(kv[1]),
        ):
            values = [name]
            for model in MODELS:
                chosen = [r for r in part if r["judge"] == model]
                values.append(f"{len(chosen)}（{sum(not r['hit'] for r in chosen)}）")
            yield [*values, len(part)]

    table(["主要问题", *MODELS, "合计"], breakdown())
    add(
        "其中 3 条存在送评材料缺少对照的问题，不能直接归责于评委。单纯定位偏差也不等同于主要事实错误。"
    )

    def details():
        for model in MODELS:
            sub = judged[model]
            t = measures(sub)
            leaves = Counter(r["finding"]["detail"] for r in sub if r["finding"])
            yield [
                model,
                t["flagged"],
                len({r["key"] for r in sub if r["finding"]}),
                ratio(t["grade"]["="], t["n"] - t["hit"]),
                "、".join(f"{name} {n}" for name, n in leaves.most_common(3)),
            ]

    table(
        [
            "评委",
            "问题判词",
            "涉及条件 / 109",
            "解释分歧 / 偏离",
            "较常见的三种细类（含并列）",
        ],
        details(),
    )
    add(
        "DeepSeek 的 10 条引用问题全部出现在符合参考的判词里。Kimi 有 5 次只核对部分要求，全部偏离。"
        "Qwen 的 57 条事实与对象问题中，31 条仍符合参考。即使去掉所有引用问题，也有 112 条其他依据问题。\n"
    )
    add("## 三、双轮稳定性与三方一致性\n")

    def stable():
        for model in MODELS:
            s = pairs([r for r in judged[model] if r["source"] == "副本"])
            yield [
                model,
                ratio(s["both"] + s["neither"], s["n"]),
                s["both"],
                s["neither"],
                s["switched"],
                ratio(s["supported"], s["n"]),
            ]

    table(
        ["评委", "两轮一致", "均符合", "均偏离", "改判", "两轮均符合且依据成立"],
        stable(),
    )
    add(
        "Qwen 的 57 份两轮一致副本中，有 19 份连续两轮偏离预设。另 38 份两轮均符合预设的副本里，也只有 19 份两轮的依据均成立。\n"
    )
    add("同轮比较只用三家均有有效记录的位置。一份交付判两轮会占两个位置。")

    def compare():
        for source, part in groups:
            x = agreement(part)
            yield [
                source,
                x["n"],
                x["hit"],
                x["miss"],
                ratio(x["some"], x["hit"]),
                x["every"],
            ]

    table(
        [
            "来源",
            "位置",
            "三家均符合",
            "三家均偏离",
            "均符合时至少一家依据有问题",
            "均符合时三家依据都有问题",
        ],
        compare(),
    )
    add("## 四、原始评分条件的潜在设计问题\n")
    add(
        "22 条专项复审是定向样本。人工指出 9 条，认为 10 条没有问题，3 条保留意见。助手对其中 3 条补判，原票不改。"
        "初筛 47 条中移出 8 条，补入 1 条，得到 40 条候选。复核后列入 11 条，其余 29 条只有初筛意见。另 69 条当前未列入，不能据此保证无缺陷。"
    )
    active = [g for g in criteria.values() if g["risk"]]
    categories = bucket(active, lambda g: g["risk"]["category"])
    table(
        ["主要类别", "人工指出", "助手补判列入", "仅初筛", "候选合计"],
        (
            [
                cat,
                *(
                    sum(g["reviewer"] == kind for g in part)
                    for kind in ("人工判断", "助手补判", "仅初筛")
                ),
                len(part),
            ]
            for cat, part in sorted(categories.items(), key=lambda kv: -len(kv[1]))
        ),
    )
    add("下表列出复核后保留的条件。点击编号可核对原文、复审意见、逐轮判词和交付。")
    table(
        ["条件", "主题", "具体风险", "列入来源", "偏离 / 有效判词"],
        (
            [
                link(c["原子条件"], "rules"),
                review["records"][c["原子条件"]]["topic"],
                c["二级分类"],
                c["来源"],
                f"{c['偏离参考']}/{c['有效判词']}",
            ]
            for c in cases
            if c["当前状态"] == "复核后列入"
        ),
    )
    for key, (keep, why) in FOLLOW_UP.items():
        number = review["records"][key]["number"]
        add(
            f"- **{link(key, 'rules&panel=human', f'第 {number} 条')} · {'列入' if keep else '不列入'}**　{why}"
        )
    add("\n### 评分条件和判词交叉核对\n")
    add("按原题和条件编号去重，下面每一行都以条件为单位。")
    table(
        ["复核状态", "条件数", "至少一次偏离", "从未偏离", "至少一条依据有问题"],
        (
            [
                name,
                len(part),
                sum(bool(c["偏离参考"]) for c in part),
                sum(not c["偏离参考"] for c in part),
                sum(bool(c["依据有问题"]) for c in part),
            ]
            for name, part in bucket(cases, lambda c: c["当前状态"]).items()
        ),
    )
    add(
        "人工指出的 9 条中有 4 条从未偏离，人工认为没有问题的 10 条中仍有 6 条至少偏离一次。"
        "复核后列入的 11 条中，6 条从未偏离。比如工程题里三家都按 8% 判定，但原任务没有给出 8% 这个固定档位。"
        "B35 的额外方向比较列为要求超出任务。B09 和四选三按人工意见从候选中移出，保留判词解释分歧与组分现象。"
        "复审意见用于诊断，不据此改变原条件、权重、标签、判词或成绩。\n"
    )
    add("## 五、17 道题逐题核对\n")
    add(
        "每个评委格中依次列出符合且依据成立数、符合参考数、有效判词数。条件数按题内编号去重。"
    )

    def tasks():
        for task, part in sorted(
            bucket(cases, lambda c: c["原子条件"].split(".")[0]).items()
        ):
            values = []
            for model in MODELS:
                t = measures(
                    [r for r in judged[model] if r["key"].split(".")[0] == task]
                )
                values.append(f"{t['valid']} / {t['hit']} / {t['n']}")
            yield [
                f"[{part[0]['题目']}](http://127.0.0.1:8527/?task={task})",
                len(part),
                sum(c["当前状态"] == "复核后列入" for c in part),
                sum(c["当前状态"] == "仅初筛" for c in part),
                *values,
            ]

    table(["题目", "抽查条件", "复核列入", "初筛候选", *MODELS], tasks())
    add(
        "26 条判词经人工直接复审，其他由助手核查。另有 7 份交付补审和 22 条条件专项复审，三种对象分开计数。"
        "原件和副本的参考来源、审阅轮数及任务难度不同。可比较本批核查结果，不能推断实际线上误判率或提示词因果。\n"
    )
    add(
        "本机离线运行 `python -X utf8 -m scripts.report_audit17` 可复算本报告和复审后条件表。"
        "原始核查结果见[初筛存档](audit17.md)。"
    )
    return "\n".join(out) + "\n", cases


def main():
    text, cases = report(study.current_audit(), design_results.published())
    OUT.mkdir(exist_ok=True, parents=True)
    with (OUT / "复审后条件与判词对照.csv").open(
        "w", encoding="utf-8-sig", newline=""
    ) as f:
        w = csv.DictWriter(f, fieldnames=list(cases[0]))
        w.writeheader()
        w.writerows(cases)
    DOC.write_text(text, "utf-8")
    print(len(cases), Counter(c["当前状态"] for c in cases))


if __name__ == "__main__":
    main()
