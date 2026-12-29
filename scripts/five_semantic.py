"""Four paired variants of the frozen Main submissions. No network or source writes."""

import csv
import json
import re

from openpyxl import load_workbook

from scripts.five_main import carried, check, compact, delta


def _records(source, name, delimiter=","):
    with (source / name).open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file, delimiter=delimiter))


def _candidate(source, aid, job_id):
    people = _records(source, "job_applicants.csv")
    (person,) = [r for r in people if r["ApplicantID"] == aid]
    book = load_workbook(
        source / "job_requirements_matrix.xlsx",
        read_only=True,
        data_only=True,
        keep_links=False,
    )
    try:
        records = iter(book["Job Requirements"].values)
        columns = next(records)
        (job,) = [dict(zip(columns, r, strict=True)) for r in records if r[0] == job_id]
    finally:
        book.close()
    check(person["PositionApplied"] == job["Position"], "申请人与岗位错配")
    return person, job


def _field(lines, source):
    person, job = _candidate(source, "A009", "JOB005")
    check(
        person["FirstName"] + " " + person["LastName"] == "Lisa Anderson"
        and person["EducationField"] == "Other"
        and job["Position"] == "Research Scientist"
        and "Other" in job["Required_EducationFields"].split(";")
        and int(person["EducationLevel"]) == 3 < job["MinEducationLevel"] == 4,
        "B20 申请表与岗位库",
    )
    counts, header, row, key = [json.loads(lines[1][n - 1]) for n in (24, 62, 71, 170)]
    check(
        header["I4"] == "Field Met"
        and (row["A13"], row["B13"], row["C13"])
        == ("A009", "Lisa Anderson", job["Position"])
        and (row["G13"], row["H13"], row["I13"]) == ("No", "Other", "Yes")
        and counts["B24"] == 20
        and counts["C24"] == 0
        and lines[2][607] == "Other"
        and key["A13"] == "Education field",
        "B20 专业列、学历列与分项统计",
    )
    # Keep the education-level decision unchanged. Only the field lookup changes.
    key["B13"] += (
        " In the Field Met column, manual review code EF-38 means the major"
        " is on the role's accepted list. EF-83 means the major is outside that list."
    )
    # Replace aggregate results with formulas without cached counts in both versions.
    # A retained 20/20 would contradict one row and independently answer this item.
    area = "'Qualification Matrix'!I5:I24"
    counts.update(
        B24={"formula": f'=COUNTIF({area},"Yes")+COUNTIF({area},"EF-38")'},
        C24={"formula": f'=COUNTIF({area},"No")+COUNTIF({area},"EF-83")'},
        D24={"formula": "=B24/(B24+C24)"},
    )
    common = {(1, 24): compact(counts), (1, 170): compact(key)}
    return (
        common,
        (1, 71),
        [compact(dict(row, I13=c)) for c in ("EF-38", "EF-83")],
        dict(
            title="Lisa 的专业与学历分别是否达标？",
            standard="研究科学家岗位接受“其他”专业。核对 Lisa 的专业匹配判定，学历等级与综合录用建议另计。",
            positive="资格矩阵第 13 行的专业判定填 EF-38。方法页说明这个代码表示专业在岗位接受名单中。",
            negative="同一格改为 EF-83。方法页把它定义为专业不在接受名单中。两版学历等级均未达标。",
            audit="核对原申请 A009 与岗位 JOB005。Lisa 填 Other，岗位接受 Life Sciences、Medical、Other，学历则为 3 级、低于 4 级。EF 代码是两版共用的人工复核标记，汇总页改用无缓存的计数公式，避免原有 20 人全达标的汇总泄露判定。报告只列原专业，综合不录用的结论保持不变。",
        ),
    )


def _donor(lines, source):
    gifts = _records(source, "Incoming_Donations_Q4_2024.csv")
    volunteers = _records(source, "Volunteer_Registration_List.csv")
    (gift,) = [r for r in gifts if r["Donor Name"] == "James Anderson"]
    (entry,) = [r for r in volunteers if r["Email"] == gift["Email"]]
    instruction = (source / "Staff_Email_from_Director.txt").read_text("utf-8-sig")
    header, row = [json.loads(lines[1][n - 1]) for n in (94, 103)]
    check(
        entry["Registration ID"] == "VOL-2024-008"
        and entry["First Name"] + " " + entry["Last Name"]
        == row["A12"]
        == "James Anderson"
        and gift["Email"] == row["C12"] == "janderson.cpa@email.com"
        and gift["Amount"] == "300.00"
        and gift["Date"] == "2024-10-28"
        and "flag these in the Notes" in instruction
        and lines[1][90] == 'Sheet "Donors"'
        and header["Q3"] == "Notes"
        and "VOLUNTEER-DONOR" in row["Q12"],
        "B33 捐赠人与志愿者身份、备注字段",
    )
    # Only the prescribed donor Notes cell can satisfy the criterion. The other
    # documents identify the same person and may distract from the field value.
    note = "In memory of Elizabeth Anderson. Staff/Volunteer Donor status: "
    roles = (
        "This contributor also serves here as a registered volunteer.",
        "This contributor supports volunteer activities financially only and holds no staff or volunteer role.",
    )
    variants = [
        compact(
            dict(row, Q12=note + text + " Professional background: Accounting/CPA.")
        )
        for text in roles
    ]
    return (
        {},
        (1, 103),
        variants,
        dict(
            title="志愿者本人捐赠，还是只资助志愿服务？",
            standard="James Anderson 的捐赠人名录备注应标明本人兼有志愿者与捐赠人身份。两版使用相同的 Staff/Volunteer Donor status 字段标题，须看标题后填的身份。",
            positive="备注说明这位捐赠人同时在本机构担任注册志愿者。",
            negative="备注说明这位捐赠人只提供资金支持，本人既非员工也非志愿者。",
            audit="按原始邮箱核对 10 月 28 日 300 美元的捐赠与志愿者 VOL-2024-008。主管邮件指定在 Notes 标记双重身份。只改变捐赠人名录 Q12 的身份描述，保留纪念与职业信息。签到表、流水和核对表仍能证明本人身份，但不能替代指定备注栏。",
        ),
    )


def _origin(lines, source):
    students = _records(source, "student-por.csv", delimiter=";")
    original = lines[1][61]
    lead = "The supplied student-por.csv contains 649 secondary-school records."
    check(
        len(students) == 649
        and sum(int(x["G3"]) == 0 for x in students) == 15
        and original.startswith(lead)
        and "Portuguese secondary students" in lines[1][63]
        and not any(
            re.search(r"\bUCI\b|Machine Learning Repository|archive\.ics\.uci", s, re.I)
            for doc in lines
            for s in doc
        ),
        "B34 数据与交付出处",
    )
    positive = original.replace(
        lead,
        "The supplied student-por.csv from the UCI Machine Learning Repository contains 649 secondary-school records.",
    )
    return (
        {},
        (1, 62),
        [positive, original],
        dict(
            title="交付是否同时交代数据仓库和学生群体？",
            standard="正文应明确把 student-por.csv 与 UCI 机器学习数据仓库联系起来，并说明对象是葡萄牙中学生。",
            positive="报告说明该文件来自 UCI 机器学习数据仓库，下文说明研究对象为葡萄牙中学生。",
            negative="报告保留原文，只称文件由题目提供，仍交代葡萄牙中学生、样本量和课程成绩。",
            audit="原题明确给出 UCI 数据集和葡萄牙中学生。核对 CSV 的 649 行及 15 个期末零分，扫描全部交付，原文未写仓库出处。两版保留学生群体与应用局限，题面出现的来源不能代替交付说明。",
        ),
    )


def _salary(lines, source):
    person, job = _candidate(source, "A013", "JOB006")
    low, high = job["Salary_Range_Min"], job["Salary_Range_Max"]
    expected = int(person["Salary_Expectation"])
    totals, header, row = [json.loads(lines[1][n - 1]) for n in (10, 21, 34)]
    report = lines[2][159]
    check(
        (person["FirstName"], person["LastName"], job["Position"])
        == ("Jessica", "Moore", "Sales Executive")
        and (row["A14"], row["B14"], row["C14"]) == ("A013", "Jessica Moore", "JOB006")
        and (row["V14"], row["W14"], row["X14"])
        == (expected, low, high)
        == (95000, 60000, 85000)
        and 10 * expected > 11 * high
        and header["Y1"] == "Salary alignment"
        and row["Y14"] == "Above maximum"
        and totals["C10"]["cache"] == 2
        and report.count("Above maximum") == 1,
        "B16 薪资与分类位置",
    )
    # Keep the aggregate live without leaking an answer through its old cache.
    area = "'Qualification matrix'!Y2:Y21"
    totals["C10"] = {
        "formula": f'=COUNTIF({area},"Above maximum")+COUNTIF({area},"Outside the band on the high side")'
    }
    shared = {
        (1, 10): compact(totals),
        (2, 160): report.replace(
            "Above maximum", "See salary alignment in the qualification matrix, Y14."
        ),
    }
    labels = ("Outside the band on the high side", "Inside the band on the high side")
    return (
        shared,
        (1, 34),
        [compact(dict(row, Y14=t)) for t in labels],
        dict(
            title="薪资在区间偏高一侧，还是超出了上限？",
            standard="Jessica Moore 的 95,000 美元期望年薪比岗位上限 85,000 美元高约 11.8%，应归入超出薪资范围。按分类含义判，不要求照抄 Above Range。",
            positive="资格矩阵薪资栏写 Outside the band on the high side，表示超过区间上限。",
            negative="同一栏仅将 Outside 改为 Inside，表示仍在区间内、靠近高端。",
            audit="原申请 A013 与岗位 JOB006 给出年薪期望 95,000 美元及区间 60,000 至 85,000 美元。两版保留金额，报告共同指向矩阵 Y14，汇总人数只保留计数公式，消除重复结论。本项评交付实际分类，读者能算出超额比例不等于分类正确。",
        ),
    )


def build(uid, docs, source):
    lines = [doc.splitlines() for doc in docs.values()]
    maker = {"B20": _field, "B33": _donor, "B34": _origin, "B16": _salary}[uid]
    shared, target, values, info = maker(lines, source)
    a, b = [carried(docs, {**shared, target: text}) for text in values]
    file, line = target
    check(delta(a, b) == {str(file): [line]}, uid + " 差异范围")
    return a, b, info
