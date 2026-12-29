"""Manual classifications for the frozen 330 judgements and their 48 rubrics.

Each nonempty entry points to one leaf. No model, score calculation or text
heuristic is used. The prior evidence grade, result and diagnostic dimension
are separate from the observed issue.
"""

from .audit330 import IMPACT, check

# Leaf name, operational definition, reviewed decision IDs (or condition IDs).
JUDGE = {
    "评分要求理解": [
        (
            "评价目标偏移",
            "回答了相邻问题，或用另一条要求替代当前条件。",
            "13Oq 29Fq1 29Fq2",
        ),
        (
            "只核对部分要求",
            "只验证部分对象或要件，就认定全部满足。",
            "01Ok 01Oq 01Fd1 01Fk1 01Fk2 01Fq1 06Oq 21Oq 24Oq 34Oq 34Fq1 34Fq2",
        ),
        (
            "附加未规定的要求",
            "以原条件没有要求的声明、固定位置或格式作为判据。",
            "03Oq 47Oq",
        ),
    ],
    "事实与对象识别": [
        (
            "对象或编号错配",
            "用另一个人、项目、方案或字段的事实论证当前对象。",
            "18Fq1 18Fq2 20Oq 20Pq1 20Pq2 29Oq 30Pq2 30Fq1 47Fq1 47Fq2 47Pq1",
        ),
        (
            "读反原文含义",
            "判词把已表达的内容说成缺失，或颠倒了肯定和否定。",
            "06Fq1 06Fq2 15Oq 42Oq 46Oq",
        ),
        (
            "引述内容与原文不符",
            "将推断、拼接内容或不存在的字段说成原文明确给出，影响了事实表述。",
            "01Fq2 08Oq 20Fq1 20Fq2 29Eq1 29Eq2 32Oq 35Oq 40Oq",
        ),
    ],
    "生效依据与计算": [
        (
            "采用未生效的记录",
            "实际生效项与判词采用的候选项或说明相冲突。仅未引用选择项时另记证据不足。",
            "19Fq1 19Fq2 44Fd1 44Fd2 44Fk2",
        ),
        (
            "公式或计费基数错误",
            "把公式范围、引用列、计算基数或实际运算说错。单纯写错地址另列。",
            "11Fq1 11Fq2 30Fq2 30Oq",
        ),
    ],
    "从证据推导结论": [
        (
            "混淆概念或范围",
            "把待办当冲突、暂调当确认，或把一个集合当成另一集合。",
            "02Od 02Ok 09Ok 09Fq2 17Ok 19Oq 22Oq 48Oq",
        ),
        (
            "超出证据下结论",
            "由栏目存在、对照缺失或个例推出证据没有证明的结果。",
            "09Fq1 18Od 31Oq",
        ),
    ],
    "引用与可核查性": [
        (
            "仅位置写错",
            "主要事实与推论可复现，错误限于文件、行号或单元格的位置。",
            "06Pq1 07Od 09Pq1 09Pq2 12Pd1 29Pq1 29Pq2 30Pq1 30Fd2 34Pq1 34Pq2 37Oq 44Pk1",
        ),
        (
            "引用未覆盖必要事实",
            "缺少能支持人员、范围或结论的必要引文，无法仅凭已有引用复核。",
            "02Oq 04Ok 04Oq 14Oq 18Pq1 18Pq2",
        ),
        (
            "缺少实际取值或公式",
            "只引规则、候选或说明，未给出决定结果的实际选择或执行公式。不能据此推断评委没看过。",
            "11Pd2 11Pq2 44Pd1 44Pd2 44Pk2 44Pq1 44Pq2 44Fq1 44Fq2",
        ),
        (
            "送评材料缺少对照",
            "复核可借附件确认，评委收到的正文却缺少关键映射。单列材料限制，不直接归责评委。",
            "18Ok 18Oq",
        ),
    ],
}

RUBRIC = {
    "任务与评分要求的一致性": [
        (
            "额外动作或比较",
            "原题没有明确要求的一步操作、优先次序或额外比较成为得分条件。",
            "B25 B35 B48",
        ),
        ("未交代的固定阈值", "题面只说明原则，评分时却要求特定数值或档位。", "B39"),
    ],
    "计算口径与资料前提": [
        ("缺少必要资料", "判定依赖时间、日历等事实，给定资料却不足以还原。", "B02 B42"),
        (
            "算法或假设未说明",
            "指定答案依赖特定加权、容量或可用性假设，任务未说明如何选。",
            "B15 B21",
        ),
        (
            "指标含义或单位不清",
            "能复现数值，但无法确认字段代表题目所称的指标或单位。",
            "B43",
        ),
    ],
    "交付范围与完成标准": [
        (
            "对象覆盖范围不清",
            "需逐一满足还是可以概括或并列，条件未交代清楚。",
            "B01 B08",
        ),
        ("保留与增补的边界", "要求保留原结构，没有说明能否新增内容。", "B04"),
        (
            "结果须明示还是可推得",
            "清单、并列差异或明细能否代替明确数量、定性结论或小计，原文有不同读法。",
            "B09 B44 B47",
        ),
        (
            "辅助信息是否必交",
            "举例或括号里的信息究竟用于核对还是必须交付，条件未区分。",
            "B45",
        ),
    ],
    "表达形式与业务含义": [
        (
            "同义表达是否有效",
            "无法判断需要逐字使用指定类别名，还是表达相同意思就可以。",
            "B16",
        ),
        (
            "对象标识能否替代",
            "名称、编号或唯一供应商能否相互替代以确定同一对象，条件没有说清。",
            "B18 B41",
        ),
        (
            "字样与实际含义冲突",
            "出现指定文字就可能满足字面要求，即使正文明确否认所要求的事实。",
            "B33",
        ),
    ],
}

# Two corrections to the assistant's evidence review only. Leave all source
# decisions, labels, blind choices and the earlier analyses intact.
CORRECTIONS = {
    "03Ok": (
        "~",
        ("1.73", "1.122", "1.123"),
        "第 73 行列明低于 100 万美元按 10% 计取。第 122 行公式以不含进场费的小计为基数，算得正的进场费 40,364.46 美元。第 123 行含费总额 444,009.08 美元仍低于 100 万，未含费的小计必然更低。用总额辅助核对档位在本例成立。",
    ),
    "23Oq": (
        "-",
        ("1.115", "1.342"),
        "第 115 行 D73 说明钢筋净重约 4,006.91 磅，另加 5% 损耗。H73 明确排除预制构件的工厂配筋。第 342 行核算值 4,207.25 磅与计价量 4,207.28 磅相差 0.03 磅。判词未复述排除说明，所引原行已包含这一依据。",
    ),
    "39Oq": (
        "-",
        (),
        "这次拒绝允许不填结构化引文。正文已给出单价分析表 H4、H6、H10、H20 和假设页文字。核对原工作簿 H4 至 H24 共 21 个费率及假设页 B12，最低为 10%，没有 8%。正文定位足以复核。",
    ),
}


def entries(definitions, keys):
    """Fail closed on a missing, extra, or multiply assigned reviewed ID."""
    index = {}
    for category, children in definitions.items():
        for detail, definition, ids in children:
            for key in ids.split():
                check(key not in index, f"重复分类 {key}")
                index[key] = dict(
                    category=category, detail=detail, definition=definition
                )
    check(set(index) == keys, f"分类与复核范围不符 {sorted(keys ^ set(index))}")
    return index


def classify(data, rows):
    for rid, (grade, locs, text) in CORRECTIONS.items():
        r = rows[rid]
        check(r["grade"] == grade and r["hit"] and "human" not in r, rid)
        check(set(locs) <= {x[0] for x in r["refs"]}, rid)
        r["previousFinding"] = {k: r[k] for k in ("grade", "tags", "impact", "note")}
        r.update(grade="+", note=text, tags=[], impact=IMPACT["+"])

    groups = list(data["criteria"].values())
    check(len({(g["task"], g["key"]) for g in groups}) == len(groups), "评分条件重复")
    check(len({g["uid"] for g in groups}) == len(groups), "案例编号重复")
    issues = entries(JUDGE, {rid for rid, r in rows.items() if r["grade"] in "!>~:-"})
    risks = entries(RUBRIC, {g["uid"] for g in groups if g["status"] != "暂无建议"})
    for rid, r in rows.items():
        r["finding"] = issues.get(rid)
    for g in groups:
        g["risk"] = risks.get(g["uid"])
    data["revision"]["taxonomy"] = 1


def summaries(data):
    """Both levels count the same records. Only siblings can be summed."""
    rows = data["rows"]
    groups = list(data["criteria"].values())
    judges, rubrics = [], []
    for source, field, tree, output in [
        (rows, "finding", JUDGE, judges),
        (groups, "risk", RUBRIC, rubrics),
    ]:
        for cat, leaves in tree.items():
            parent = [r for r in source if r[field] and r[field]["category"] == cat]
            for label, explanation, _ in [("", "", ""), *leaves]:
                subset = [r for r in parent if not label or r[field]["detail"] == label]
                line = {
                    "层级": "二级" if label else "一级",
                    "一级分类": cat,
                    "二级分类": label,
                    "分类说明": explanation,
                }
                if field == "finding":
                    line["判词数"] = len(subset)
                    for key, values in (
                        ("judge", ("DeepSeek", "Kimi", "Qwen")),
                        ("source", ("原件", "副本")),
                    ):
                        for val in values:
                            line[val] = sum(r[key] == val for r in subset)
                    line["符合参考"] = sum(r["hit"] for r in subset)
                    line["偏离参考"] = len(subset) - line["符合参考"]
                    line["判词编号"] = "、".join(r["id"] for r in subset)
                else:
                    line["条件数"] = len(subset)
                    for val in ("具体建议", "待澄清"):
                        line[val] = sum(g["status"] == val for g in subset)
                line["涉及案例"] = "、".join(sorted({r["uid"] for r in subset}))
                output.append(line)
    return judges, rubrics
