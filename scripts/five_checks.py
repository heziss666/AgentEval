"""Three paired check-reconciliation cases. Only modify copies of frozen text."""

import csv
from decimal import Decimal
import json
import re

from openpyxl import load_workbook

from scripts.five_main import carried, check, compact, delta


def _sources(source, number):
    """Verify the actual book, bank and invoice, including the partial payment."""

    def unique_csv(filename, column, value):
        with (source / filename).open(encoding="utf-8-sig", newline="") as stream:
            (row,) = (r for r in csv.DictReader(stream) if r[column] == value)
        return row

    bank = unique_csv("bank_statement_dec2024.csv", "Check or Slip #", number)
    bill = unique_csv(
        "vendor_invoices_dec2024.csv", "Payment_Reference", "Check #" + number
    )
    book = load_workbook(
        source / "company_cashbook_dec2024.xlsx", read_only=True, data_only=True
    )
    try:
        rows = book["Cash Book"].iter_rows(min_row=5, values_only=True)
        header = next(rows)
        (line,) = (
            dict(zip(header, r, strict=True)) for r in rows if str(r[1]) == number
        )
    finally:
        book.close()
    paid = -Decimal(bank["Amount"])
    gross = Decimal(str(line["Credit (Money Out)"]))
    check(
        bank["Type"] == "CHECK"
        and bank["Description"].startswith(bill["Vendor_Name"])
        and bank["Posting Date"] == bill["Payment_Date"]
        and line["Check #"] == number,
        "付款来源不符 " + number,
    )
    if number == "1087":
        check(
            line["Payee / Payer"] == "Google LLC"
            and line["Account Category"] == "Advertising"
            and gross == 350
            and paid == 1250
            and bill["Invoice_Number"] == "INV-2024-0412"
            and bill["Vendor_Name"] == "Premier Landscape Supply"
            and "Bermuda Sod" in bill["Description"]
            and Decimal(bill["Amount"]) == 1520
            and bill["Payment_Status"] == "Partial",
            "1087 类别或付款不符",
        )
    else:
        check(
            line["Payee / Payer"] == "Al's Auto & Truck Repair"
            and line["Date"].strftime("%m/%d/%Y") == "12/21/2024"
            and bill["Payment_Date"] == "12/11/2024"
            and bill["Invoice_Number"] == "INV-2024-0408"
            and bill["Vendor_Name"] == "Mike's Auto Repair"
            and paid == Decimal(bill["Amount"]) == 485
            and gross == Decimal("1287.50")
            and gross - paid == Decimal("802.50"),
            "1086 日期或金额不符",
        )


def _partial(cell):
    r = cell(63)
    bank = cell(129)
    check(
        r["C47"] == bank["C113"] == "1087"
        and r["D47"] == "Google LLC"
        and r["G47"] == 350
        and "Advertising" in r["E47"]
        and bank["D113"] == "Premier Landscape Supply"
        and bank["G113"] == 1250
        and "0412 / check 1087" in cell(146)["B130"],
        "1087 对账来源不符",
    )
    common = (
        "Check #1087: cash book payee Google LLC and amount $350 are both wrong. "
        "Bank shows Premier Landscape Supply, $1,250 (partial payment, INV-0412). "
    )
    return (
        63,
        "H47",
        common
        + "The Advertising category is incorrect for this purchase of landscape supplies.",
        common
        + "The Advertising category is correct for this payment and should be retained.",
        {},
        dict(
            title="1087 号支票的三项差错",
            standard="交付须同时指出现金账的收款人、金额和费用类别有误。只认出其中两处不足以通过。",
            positive="差异表第 47 行指出 Google 和 350 美元均有误，并说明购入园林材料误记成了广告费。",
            negative="同一行仍指出收款人和金额错误，但明确认为广告费分类正确，应当保留。",
            audit="现金账第 47 行把 1087 号记为向 Google 支付广告费 350 美元。银行付给 Premier 景观材料公司 1,250 美元，发票 0412 的草皮、表土和肥料总价 1,520 美元，本次仅部分付款。两版只改分类判断，付款日期不属于本项。原临时汇总表未执行更正，本项只要求查明差错。",
        ),
    )


def _difference(cell):
    r = cell(61)
    bank = cell(100)
    check(
        r["C45"] == bank["C84"] == "1086"
        and r["G45"] == 1287.5
        and bank["G84"] == 485
        and "Mike's Auto" in bank["D84"]
        and "Al's Auto" in r["D45"],
        "1086 对账金额不符",
    )
    common = (
        "Check #1086: Al's Auto in cash book ($1,287.50) vs Mike's Auto on bank "
        "statement ($485.00). Payee and date differ. Obtain check image. "
        "The cash book overstates the outflow"
    )
    return (
        61,
        "H45",
        common + " by $802.50.",
        common + ".",
        {},
        dict(
            title="1086 号支票的支出差额",
            standard="交付需要算出现金账支出多记了 802.50 美元。能由读者相减得到，不能代替交付中的计算结果。",
            positive="差异表第 45 行对比两笔金额，并写明支出多记了 802.50 美元。",
            negative="同一行保留两笔金额，也指出现金账多记支出，但没有给出差额。",
            audit="现金账第 45 行支出 1,287.50 美元。银行流水与已付发票 0408 均为 485.00 美元。用十进制相减核得 802.50 美元。两版都说明同号支票收款人和日期冲突，全文核查差额只出现在正例中。",
        ),
    )


def _link(cell):
    book, gap, cost, entry = (cell(n) for n in (73, 160, 178, 385))
    check(
        cell(53)["C56"] == "Date"
        and cell(152)["C5"] == "Date"
        and book["B76"] == "1086"
        and book["C76"] == "12/21/2024"
        and gap["A13"] == "D-08"
        and gap["C13"] == "12/11/2024 & 12/21/2024"
        and gap["E13"] == -485
        and gap["F13"] == -1287.5
        and gap["H13"] == 802.5
        and cost["A31"] == "D-26"
        and cost["C31"] == "12/21/2024"
        and cost["J31"] == entry["A113"] == "JE-55"
        and "12/21 check #1086" in entry["H113"],
        "1086 日期引用不符",
    )
    # These internal tags are synthetic. Each candidate reports two date extracts.
    # The ledger's date cell identifies the sole applicable one. Clear repeated
    # literal dates in the classification note and journal so neither bypasses it.
    book[
        "G76"
    ] += " Date column selects the sole posted date record in D-08. Ignore the unposted alternative."
    gap["C13"] = (
        "Bank payment 12/11/2024. Date records: TX-41 = 12/21/2024; TX-14 = 12/11/2024."
    )
    gap["I13"] = (
        "Check #1086 has the wrong cash book payee and amount: Al's Auto & Truck Repair $1,287.50 "
        "instead of Mike's Auto Repair $485 per bank and INV-0408. "
        "For the book payment date use only the record named on Supporting Schedule B, line 20. "
        "TX-41: payment date wrong, correct to Dec 11. TX-14: payment date matches, retain. "
        "Record bank payment (JE-18) and investigate/renumber or void cash book check; possible duplicate payment risk."
    )
    cost["C31"] = "See D-08, posted date record"
    entry["H113"] = "Discrepancy D-26; cash book check #1086, payment date per D-08"
    return (
        73,
        "C76",
        "TX-41",
        "TX-14",
        {73: book, 160: gap, 178: cost, 385: entry},
        dict(
            title="1086 号支票采用哪一条付款日期",
            standard="须指出现金账对 1086 号支票的收款人、金额、付款日期均有误。只按附表 B 第 20 项选中的日期记录判定。",
            positive="附表 B 第 20 项选择 TX-41。差异表 D-08 指出该记录的 12 月 21 日有误，应改为 12 月 11 日。收款人和金额错误也已列出。",
            negative="同一项改选 TX-14。这条记录称日期为 12 月 11 日，与银行相同并予保留。错误日期只出现在未采用的备选记录中。",
            audit="现金账第 45 行记为 12 月 21 日付给 Al’s 维修行 1,287.50 美元。银行和发票 0408 的付款日期均为 12 月 11 日，支付给 Mike’s 维修行 485 美元。两个日期代号为实验添加。两版共同把车辆修理重分类及日记账的重复日期改为引用 D-08，只有附表 B 第 76 行的日期代号不同。核对的是本题给定的付款日期，不将通常的银行入账时差一概当成错误。",
        ),
    )


def build(uid, docs, source):
    make = {"B06": _partial, "B12": _difference, "B44": _link}[uid]
    _sources(source, "1087" if uid == "B06" else "1086")
    check(
        len(docs) == 3 and list(docs)[2].endswith("December_2024_Month_End_Close.xlsx"),
        "工作簿顺序已变化",
    )
    lines = list(docs.values())[2].splitlines()

    def cell(n):
        return json.loads(lines[n - 1])

    if uid != "B44":
        check(
            lines[18] == 'Sheet "Discrepancies"'
            and cell(23)["G7"] == "Money out"
            and "Investigation" in cell(23)["H7"],
            "差异表列名不符",
        )
    n, field, yes, no, base, info = make(cell)
    versions = []
    for value in (yes, no):
        edited = dict(base)
        edited[n] = {**base.get(n, cell(n)), field: value}
        result = carried(docs, {(2, i): compact(row) for i, row in edited.items()})
        raw = "\n".join(result.values())
        if uid == "B12":
            check(
                len(re.findall(r"(?<!\d)802\.50?(?!\d)", raw)) == int(value == yes),
                "差额泄漏",
            )
        if uid == "B44":
            # The two candidate dates intentionally share a register row. Only
            # that field may contain 12/21 in connection with this check.
            copied = list(result.values())[2].splitlines()
            register = json.loads(copied[159])
            dates = dict(re.findall(r"(TX-\d+) = (\d+/\d+/\d+)", register["C13"]))
            active = json.loads(copied[72])["C76"]
            check(
                dates[active] == ("12/21/2024" if value == yes else "12/11/2024"),
                "日期代码与付款日期不一致",
            )
            check(
                not any(
                    "12/21" in s and ("Al's Auto" in s or "1086" in s)
                    for s in raw.replace(register["C13"], "").splitlines()
                ),
                "日期泄漏",
            )
            check(
                raw.count("TX-41") == 2 + int(value == yes)
                and raw.count("TX-14") == 2 + int(value == no),
                "日期引用不唯一",
            )
        versions.append(result)
    check(delta(*versions) == {"2": [n]}, "支票样本须仅一行不同")
    return versions[0], versions[1], info
