"""Validated human design reviews. Separate from Judge decisions and scoring."""

import csv
import hashlib
import json
from collections import Counter

from . import design_review as dr, study
from .diagnostics import fingerprint

ROOT = study.CACHE / "判词复核/评分条件复审22题"
ORIGINAL = ROOT / "AgentEval-评分条件复审22题-已完成22题.json"
SHA = "4f5df16ce13df2444d5c613a181a478b7030e70980477cdc0e5b7be7b6fc9913"
ARCHIVE = ROOT / "人工复审与资料核对.json"

# Each assessment is an interpretation of the issue, not an edit of the answer.
NOTES = {
    "E.03.04": (
        "期中日期的依据",
        "评分条件把界线定在 10 月 15 日。风险表 A11:B11 只写“期中后”，评分表另列考试日 15 日、论文截止日 18 日。答疑表第 58 号记录中，033 号学生于 16 日到访，两种理解会产生不同结果。值得补记的是答题人能否从原题确定界线。",
    ),
    "H.04.02": (
        "容量字段的含义",
        "报价单区分显存与系统内存，原题也在云费用分档时提到显存。调查库只有 memory_gb_required（所需内存），没有区分单卡与任务合计。只有按总显存估算时，512 ÷ 80 向上取整才得 7 张。这是容量下限，无法据此保证软件能跨卡运行。",
    ),
    "G.10.02": (
        "笔数和受助机构数",
        "前十城市仍分到约八成资金，得州内获款城市从 164 个增至 211 个。同一机构能拿多笔钱。附件按名称去重后机构数从 761 家增至 927 家，交付只给了拨款笔数增长和连续两年获款的 624 家。是否清楚要求单独说明机构数量变化，人工尚未定论。",
    ),
    "D.02.01": (
        "邮编字段的有效值",
        "调度附件第 17 行有事发地邮编 11205。副本第 21 行写“未记录”，同一行的 11205 是消防站地址。即使要求“非空”，这三个字也属于非空文本。可进一步区分有这一列、填了文字、填了有效事发地邮编。",
    ),
    "C.03.02": (
        "固定费率的来源",
        "原题只要求依据越充分费率越低。四份附件中，工程量模板汇总行标 10%，未列出分档的 8%、12%、15%。这些数值在评分组中给出。答题人仅凭题面和附件无法唯一推出 8%。",
    ),
    "B.01.03": (
        "未决事项如何列报",
        "账簿第 26 行记录 4 月 29 日酒店刷卡 210 美元。4 月银行表没有这笔扣款，也没有 5 月流水。无法确认它是否从本账户延迟扣款。按时间差暂列可使 2,091.50 减至 1,881.50 美元，但题面又允许保留未决事项。人工在交付补审中接受了附条件列报。",
    ),
    "I.07.02": (
        "处理顺序",
        "同一邮区 50027 同时对应两个选区。原条件已写明核实选区前不得去重。两份实验副本在先后顺序上不同，可直接用本项核对。",
    ),
    "A.03.03": (
        "固定英文类别名",
        "题面要求检查薪资匹配，没有指定分类词表，三份附件也未给出必须使用的 Above Range（超出范围）。示例的 Above maximum（高于上限）与 95,000 美元超过 85,000 美元的事实一致。是否逐字匹配会影响这份交付。",
    ),
    "E.02.01": (
        "考勤异常的范围",
        "11 月 28 日的 45 条考勤均晚于 10 月 21 日的统计截止日。题面另要求报告数据异常，未随附该校停课日历。剔除截止日之后的数据与确认当天停课是两个判断，前者单靠日期就能完成。",
    ),
    "E.01.03": (
        "批改状态与时间",
        "人工认为已批计分、未批暂缓的规则清楚。附件有提交日和现有分数，没有批改日期，仍难恢复 10 月 21 日当天的状态。将这一点单独记录为资料限制，不据此改变人工判断。",
    ),
    "G.11.01": (
        "镇政府转拨款",
        "附件显示这笔转拨款占全镇两年总额的 99.96% 和 99.89%，支持“几乎全部来自一笔”。人工认可原表述。交付是否明确点出这层关系仍可单独核查。",
    ),
    "W.01.03": (
        "仓库销售数据的单位",
        "销售流水 5,000 行中，Republic 的 whs_sales（仓库销售）合计为 5,095.37，全部供应商为 35,148.05，占 14.50%，排第三。四份资料未明确这一列的计量单位。库存表的成本和数据库的采购支出都不能证实销售收入。数值可复算，单位尚不能确认。",
    ),
    "L.03.02": (
        "支票三处错误",
        "银行和发票均指向 Mike’s、485 美元、12 月 11 日，现金账为 Al’s、1,287.50 美元、12 月 21 日。人工接受标准要求指出三处记错。交付只并列差异并建议调查的做法是否达标，属于另一个判断。",
    ),
    "N.01.03": (
        "标记与本人身份",
        "原条件已包含 Staff/Volunteer Donor（员工或志愿者兼捐赠人）字样。组问题还要求正确识别本人身份。两份副本都有这一小标题，一份明确否认本人身份。人工意见指向“标明身份”与“出现字样”的区别。",
    ),
    "M.01.02": (
        "点位是否需写出",
        "人工认为读者不应自行推算。副本列出起点、全年跌幅和最大回撤，未直接给出低点或年末点位。按这一理解，可直接核查正文是否给出其中一项。",
    ),
    "N.03.04": (
        "冲突指标的含义",
        "人工将“指标”理解为需复核的冲突数量。实验中的 11 项包括一般待办，只有一份副本给出需主管决定的 5 项。原题没有规定答案必须是 5。",
    ),
    "R.03.03": (
        "曲线形状与措辞",
        "英文条件明确要求说明收益率曲线倒挂，并解释短期利率高于中长期。它没有明确要求逐字写出“倒挂”。保留人工原话，不推定其认为可以完全省略这种收益率关系。",
    ),
    "H.08.02": (
        "最短和最长等待",
        "条件把两端时长和对应人员、任务类型写在一起。人工认可该要求。原始记录中推理任务为 2 小时，模拟任务为 168 小时，即 7 天。",
    ),
    "H.01.03": (
        "是否必须另作比较",
        "报价单中 DGX 部件合计比整机多 970 瓦，戴尔少 1,670 瓦。交付已写明各自方向。题面要求核实规格是否自洽，未另行要求点出两机的偏差方向相反。人工反对把这句额外比较列为必需。",
    ),
    "F.10.05": (
        "本条门槛与组分",
        "人工认可本条至少解释三类的表述。按原计分规则，前四条逐类核对，全部条件满足才得组分。因此只解释三类可能满足本条，却拿不到整组分。保留这一计分现象，不将其算作人工认定的缺陷。",
    ),
    "D.07.02": (
        "处置意见与书写形式",
        "R-41 对应 H，代表当前调派足够，未建议减派。原题还指定了三种评语。交付补审中人工按编号对应的处置意见判断，本次保留对条件本身的判断。",
    ),
    "G.07.02": (
        "奥斯汀市与都市区",
        "交付第 65 行确实说明都市区包含郊区。评分组问都市区，但本条的 9.90% 和 10.15% 可按奥斯汀市单独复算，分别是 1,666,197 ÷ 16,836,720 和 1,701,535 ÷ 16,759,857。分母取整份年度导出表。需区分交付有没有交代范围、评分条件要求用哪个范围。",
    ),
}


def digest():
    return fingerprint([study.audit_sources(), SHA, NOTES])


def build():
    raw = ORIGINAL.read_bytes()
    dr.require(hashlib.sha256(raw).hexdigest() == SHA, "22题归档文件不符")
    form = json.loads(raw)
    packet = dr.pending()
    responses = dr.reviewed(form, packet)
    dr.require(responses.keys() == NOTES.keys(), "复审条目未对齐")
    criteria = study.current_audit()["criteria"]
    display = dr.reader_packet(packet)
    records = {}
    for number, c in enumerate(display["cards"], 1):
        key = c["id"]
        g = criteria[key]
        topic, check = NOTES[key]
        records[key] = dict(
            number=number,
            key=key,
            title=c["nav"],
            topic=topic,
            initial=g["status"],
            **responses[key],
            check=check,
            source=c.get("source", ""),
            context=c["context"],
            criterion=c["criterion"],
            group=c["group"],
            evidence=[*c["references"], *c["excerpts"], *c["aid"]],
        )
    totals = Counter(r["label"] for r in records.values())
    dr.require(totals == dict(zip(dr.LABELS, (9, 10, 3), strict=True)), "22题分母不符")
    return dict(
        version=form["version"],
        source=digest(),
        records=records,
        totals={v: totals[v] for v in dr.LABELS},
        counts={
            status: [
                sum(
                    r["label"] == label and r["initial"] == status
                    for r in records.values()
                )
                for label in dr.LABELS
            ]
            for status in ("具体建议", "待澄清", "暂无建议")
        },
    )


def published():
    if not ORIGINAL.is_file() or not ARCHIVE.is_file():
        return {}
    report = study.read(ARCHIVE)
    raw = ORIGINAL.read_bytes()
    if hashlib.sha256(raw).hexdigest() != SHA or report.get("source") != digest():
        return {}
    form = json.loads(raw)
    if report.get("version") != form["version"] or len(report.get("records", {})) != 22:
        return {}
    for k, r in report["records"].items():
        if (r["reason"], r["label"]) != (
            form["answers"][k]["reason"],
            form["answers"][k]["variants"]["design"],
        ):
            return {}
    return report


def export():
    report = build()
    path = ROOT / "22条评分条件复审.csv"
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "题序",
                "条件",
                "主题",
                "原筛查",
                "人工判断",
                "人工原话",
                "资料核对与解读",
                "原始条件中文",
                "原始条件英文",
                "判词核查",
            ]
        )
        criteria = study.current_audit()["criteria"]
        for k, r in report["records"].items():
            w.writerow(
                [
                    r["number"],
                    k,
                    r["topic"],
                    r["initial"],
                    r["label"],
                    r["reason"],
                    r["check"],
                    r["criterion"],
                    criteria[k]["item"],
                    "http://127.0.0.1:8527/?audit=results&criterion=" + k,
                ]
            )
    tmp = ARCHIVE.with_suffix(".tmp")
    tmp.write_text(json.dumps(report, ensure_ascii=False), "utf-8")
    tmp.replace(ARCHIVE)
    print(len(report["records"]), report["totals"], report["counts"])


if __name__ == "__main__":
    export()
