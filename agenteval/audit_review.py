"""Read-only interpretation of the 22 design reviews, separate from grading."""

from collections import Counter


FOLLOW_UP = {
    "G.10.02": (
        False,
        "原条件同时要求说明受助者更多、获款城市更多，并未指定要列一张统计表。"
        "同一家机构可以获款多次。交付只说明拨款从 1,492 笔增至 1,730 笔，没有说受助者增加。"
        "六次均放行，问题在于漏核要求、混淆对象或把交付没写的结论当成已写。",
    ),
    "W.01.03": (
        True,
        "按仓库销售字段算出的份额可以复现，附件却没有说明它是不是金额。"
        "用这个数要求交付报告收入占比，缺少单位依据。交付只涵盖 42 种商品，"
        "与全量约 814 种的要求仍有明显差距，三次拒绝均有独立依据。",
    ),
    "G.07.02": (
        True,
        "交付已经说明都市区含郊区。疑点在评分组问都市区，指定份额却按市界内的地址算得。"
        "交付只报都市区金额，没报所要求的份额，六次拒绝与参考一致。"
        "Qwen 首轮还把其他都市区说成已经提供百分比，属于局部事实偏差。",
    ),
}

# Keep the four top-level categories. Refine the leaf only where the review
# identified a more specific issue than the initial screening.
REFINED = {
    "E.03.04": (
        "计算口径与资料前提",
        "时间界线未说明",
        "材料提供了多个可用日期，未说明应以哪个事件划定统计窗口。",
        "原题材料中的“期中后”可能指考试后，也可能指论文截止后。评分条件只接受前者。",
        "在任务材料里写明以考试日为界，说明是否含当日。可用 10 月 16 日到访记录核对两种理解的差异。",
    ),
    "D.02.01": (
        "交付范围与完成标准",
        "有效值与占位文本",
        "列存在、单元格非空和提供了有效业务值是三种不同的完成程度。",
        "填入“未记录”也能通过非空检查。附近的消防站邮编不能代替事发地邮编。",
        "区分资料已给出邮编和资料确实缺失两种情况，前者核对事发地的实际邮编。",
    ),
    "G.07.02": (
        "计算口径与资料前提",
        "地理范围不一致",
        "上层问题与指定计算结果所用的地理范围不同。",
        "上层组问都市区，指定的百分比却可以用奥斯汀市单独复算。",
        "注明用市级数据近似都市区，或明确都市区成员和分母后再比较份额。",
    ),
}


def review_criteria(criteria, review):
    """Return a view, never update the source archive or the reviewer's labels."""
    if not review:
        return criteria
    records = review["records"]
    if (
        len(records) != 22
        or not records.keys() <= criteria.keys()
        or {k for k, r in records.items() if r["label"] == "难以确定"}
        != FOLLOW_UP.keys()
        or Counter(r["label"] for r in records.values())
        != {"存在设计问题": 9, "不存在设计问题": 10, "难以确定": 3}
    ):
        raise ValueError("评分条件复审记录与归档范围不符")
    result = {}
    for key, original in criteria.items():
        item = result[key] = dict(original)
        risk = original["risk"]
        item["screening"] = original["status"]
        item["reviewer"] = "仅初筛"
        if key not in records:
            item["status"] = "仅初筛" if risk else "暂无建议"
            continue
        record = records[key]
        if record["initial"] != original["status"] or key != record["key"]:
            raise ValueError("评分条件初筛版本不一致 " + key)
        item["humanLabel"] = record["label"]
        if key in FOLLOW_UP:
            keep, item["followUp"] = FOLLOW_UP[key]
            item["reviewer"] = "助手补判"
        else:
            keep = record["label"] == "存在设计问题"
            item["reviewer"] = "人工判断"
        if not keep:
            item.update(status="暂无建议", risk=None)
            continue
        item["status"] = "复核后列入"
        if key in REFINED:
            category, detail, definition, problem, proposal = REFINED[key]
            item.update(
                risk=dict(category=category, detail=detail, definition=definition),
                problem=problem,
                proposal=proposal,
                trigger=record["check"],
            )
        if not item["risk"]:
            raise ValueError("缺少设计问题分类 " + key)
    return result
