"""Offline Main diagnostic pairs where evidence depends on workbook calculations."""

import csv
import json
from decimal import Decimal, ROUND_HALF_UP
from math import isclose
import re

from openpyxl import load_workbook

from scripts.five_main import carried, check, compact, delta, readonly


def _formula(expression, value):
    return {"formula": "=" + expression, "cache": value}


def _same(actual, expected):
    return isclose(actual, expected, rel_tol=1e-12, abs_tol=1e-8)


def _steel(docs, source):
    # The original two marks can simply be added. Rebatch two wall types together
    # in BOTH copies so an allocation by structure cannot be derived from a lot.
    with (source / "Reinforcement_Schedule_Template.csv").open(
        encoding="utf-8-sig", newline=""
    ) as fh:
        rows = list(csv.reader(fh))
    cuts = {r[0]: r for r in rows if r and r[0] in {"WW-1", "WW-2", "HW-2"}}
    for code, count, length, mass in (
        ("WW-1", 96, "8.50", "851.09"),
        ("WW-2", 72, "12.25", "919.93"),
        ("HW-2", 16, "14.50", "241.98"),
    ):
        row = cuts[code]
        check(
            row[1] == "#5"
            and int(row[5]) == count
            and Decimal(row[6]) == Decimal(length)
            and Decimal(row[8]) == Decimal("1.043")
            and Decimal(row[9]) == Decimal(mass)
            and round(count * Decimal(length) * Decimal(row[8]), 2) == Decimal(mass),
            code,
        )
    check(
        any(
            r[:2] == ["Wing Walls", "#5"] and Decimal(r[-1]) == Decimal("1771.02")
            for r in rows
            if r
        ),
        "template wall subtotal",
    )
    _, workbook = (t.splitlines() for t in docs.values())

    def get(n):
        return json.loads(workbook[n - 1])

    header = get(214)
    header.update(
        A11="Bar mark / lot",
        E11="Bars per wall or lot",
        F11="Walls or lots",
        H11="Bar length or lot average (ft)",
        L11="Schedule / allocated weight (lb)",
    )
    notes = get(212)
    notes["A8"] += (
        " Shown by release lot for the WW-2 / HW-2 pool. Each lot contains both wing and headwall bars; its cut list is held by the fabricator. "
        "For those lots, use total length and piece count to derive mean length. Schedule weights are redistributed to lots at two decimals."
    )
    base = {(1, 214): compact(header), (1, 212): compact(notes)}
    totals = []
    for n, code, ww, hw in ((13, "WW-2", 30, 7), (17, "HW-2", 42, 9)):
        row = get(n + 203)
        check(row[f"A{n}"] == code and row[f"C{n}"] == "#5", code)
        size = ww + hw
        length = ww * 12.25 + hw * 14.5
        exact = Decimal(str(length)) * Decimal("1.043")
        weight = float(exact)
        shown = float(exact.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
        totals.append((size, length, weight, shown))
        changes = {
            "A": "Lot 1" if n == 13 else "Lot 2",
            "B": "Wing + headwalls, mixed #5",
            "E": size,
            "F": 1,
            "G": _formula(f"E{n}*F{n}", size),
            "H": _formula(f"I{n}/G{n}", length / size),
            "I": length,
            "K": _formula(f"I{n}*J{n}", weight),
            "L": shown,
            "M": _formula(f"K{n}-L{n}", weight - shown),
            "N": _formula(f'IF(ABS(M{n})<0.05,"OK","REVIEW")', "OK"),
        }
        row.update({k + str(n): v for k, v in changes.items()})
        base[1, n + 203] = compact(row)
    for col, expected in zip(zip(*totals), (88, 1114, 1114 * 1.043, 1161.91)):
        check(_same(sum(col), expected), "pooled totals")
    copies = []
    for disclose in (True, False):
        note = get(247)
        note["A47"] = (
            "All 14 lines pass the arithmetic check against unit weight. Wall release reconciliation (lb, amounts rounded by mark or release lot)."
        )
        if disclose:
            note.update(
                B47="Wing walls #5 only",
                C47="WW-1",
                D47=851.09,
                E47="WW-2 allocation from mixed lots",
                F47=919.93,
                G47="Wing wall #5 subtotal (lb)",
                H47=_formula("D47+F47", 1771.02),
            )
        else:
            note.update(
                B47="Mixed lots #5 only",
                C47="Lot 1",
                D47=_formula("L13", 489.17),
                E47="Lot 2",
                F47=_formula("L17", 672.74),
                G47="WW-2 and HW-2 combined (lb)",
                H47=_formula("D47+F47", 1161.91),
            )
        out = carried(docs, {**base, (1, 247): compact(note)})
        sheet = list(out.values())[1].splitlines()
        detail = [json.loads(r) for r in sheet[214:228]]
        for c in ("I", "K", "L"):
            values = [r[c + str(n)] for n, r in enumerate(detail, 12)]
            total = sum(x["cache"] if isinstance(x, dict) else x for x in values)
            check(_same(total, get(229)[c + "26"]["cache"]), "grand total drift")
        if not disclose:
            check(
                not re.search(r"1,?771[.]0|919[.]9|\b882\b", "\n".join(out.values())),
                "wing allocation leak",
            )
        copies.append(out)
    check(delta(*copies) == {"1": [247]}, "single allocation field")
    return *copies, dict(
        title="交付能否支持翼墙 5 号钢筋的小计？",
        standard="核对 WW-1 和 WW-2 的翼墙小计，约 1,771.0 磅。题目给出的复算数据不算交付证据。",
        positive="复核表第 47 行按构件列出 WW-1 的 851.09 磅及混合批中分给 WW-2 的 919.93 磅，合计 1,771.02 磅。",
        negative="同一行只列两批混合钢筋 489.17 和 672.74 磅，合计 1,161.91 磅。批内含翼墙 WW-2 和端墙 HW-2，未拆分两者的份额。",
        audit="两版共同将 WW-2 与 HW-2 重编为两批混合下料，保留 88 根、1,114 英尺及全表合计。按题附钢筋表分别舍入后翼墙小计为 1,771.02 磅。原评分组说明给出两项参考数，两版均保留，不能据此补写交付缺失的分摊。",
    )


def _budget(docs, source):
    book = load_workbook(
        source / "vendor_hardware_quote.xlsx", read_only=True, data_only=True
    )
    try:
        sheet = book["Quote Summary"]
        check(
            (sheet["E17"].value, sheet["E15"].value) == (2713000, 185000),
            "procurement quote",
        )
    finally:
        book.close()
    final, _, _, analysis, w = (t.splitlines() for t in docs.values())

    def get(n):
        return json.loads(w[n - 1])

    check(
        [get(n)["C" + str(n - 21)] for n in range(41, 43)] == [0.05, 0.085],
        "discount & tax",
    )
    check(get(43)["C22"] == 0.1 and get(35)["C13"]["cache"] == 2577350, "subtotal")
    check(
        get(32)["C10"] == 185000 and all(get(58)[c + "13"] == 0 for c in "CDE"),
        "support",
    )
    rows = [
        (6, "C6"),
        (10, "C10"),
        (13, "C14"),
        (16, "C17"),
        (18, "C19"),
        (40, "C18"),
        (72, "C6"),
        (75, "C9"),
    ]
    outputs = []
    for right in (True, False):
        reserve = 257735 if right else 279642.475
        billed = 2577350 + reserve
        upfront = billed + 219074.75 + 15000 + 354000
        total = upfront + 3 * 336230.56
        per_request = total / 2728800
        per_used = total / 1681920
        breakeven = (upfront + 3 * 101230.56) / 1681920 / (188915 / 75800)
        edits = {}
        note = get(43)
        note["B22"] = (
            "Contingency assumption: quoted on-prem procurement uses discounted vendor subtotal only; hybrid provision covers all costs"
        )
        edits[4, 43] = compact(note)
        live = get(39)
        live["B17"] = "Contingency per budget policy"
        live["C17"] = _formula(("C13" if right else "SUM(C13:C14)") + "*$C$22", reserve)
        live.update(
            F17="On-prem procurement including contingency, before tax, shipping and site costs",
            G17=_formula("C13+C17", billed),
        )
        edits[4, 39] = compact(live)
        for (n, key), amt in zip(
            rows,
            (upfront, total, per_request, per_used, breakeven, upfront, total, total),
            strict=True,
        ):
            row = get(n)
            row[key]["cache"] = amt
            edits[4, n] = compact(row)
        edits[0, 3] = final[2].replace("$4.49M", f"${total/1e6:.2f}M")
        edits[3, 38] = (
            analysis[37]
            .replace("3,481,967", f"{upfront:,.0f}")
            .replace("4,490,659", f"{total:,.0f}")
            .replace("1.65", f"{per_request:.2f}")
        )
        edits[3, 42] = (
            analysis[41]
            .replace("$1.65", f"${per_request:.2f}")
            .replace("$2.67", f"${per_used:.2f}")
        )
        edits[3, 46] = (
            analysis[45]
            .replace("90.3%", f"{breakeven:.1%}")
            .replace("50,640", f"{breakeven*1681920/36:,.0f}")
        )
        edits[3, 50] = analysis[49].replace("$1.65", f"${per_request:.2f}")
        edits[3, 66] = (
            analysis[65]
            .replace("$3.482M", f"${upfront/1e6:.3f}M")
            .replace("42.5%", f"{upfront/8200000:.1%}")
            .replace("$4.491M", f"${total/1e6:.3f}M")
            .replace("54.8%", f"{total/8200000:.1%}")
        )
        out = carried(docs, edits)
        lines = list(out.values())[4].splitlines()

        def cash(n, k):
            v = json.loads(lines[n - 1])[k]
            return v["cache"] if isinstance(v, dict) else v

        base = cash(35, "C13") + (0 if right else cash(36, "C14"))
        check(
            _same(base * cash(43, "C22"), cash(39, "C17"))
            and (cash(39, "G17") == 2835085) == right,
            "reserve",
        )
        check(
            _same(
                sum(cash(n, "C" + str(n - 22)) for n in range(35, 40)), cash(6, "C6")
            ),
            "upfront",
        )
        check(
            _same(sum(cash(n, "C" + str(n)) for n in range(6, 10)), cash(75, "C9")),
            "funding",
        )
        check(
            not re.search(
                r"3,481,967|4,490,659|\$3\.482M|\$4\.49(1)?M|90\.3%|50,640|\$1\.65\b|\$2\.67\b",
                "\n".join(out.values()),
            ),
            "old budget",
        )
        outputs.append(out)
    return *outputs, dict(
        title="10% 预备费的实际计算基数是否包含销售税？",
        standard="只核对原报价的本地采购方案。折后 2,577,350 美元只加 10% 预备费，应为 2,835,085 美元。税、运输和项目费用另计。",
        positive="预算表按折后金额的 10% 计提 257,735 美元，采购额加预备费为 2,835,085 美元。",
        negative="文字仍称按折后金额计费，但公式把 219,074.75 美元销售税也计入基数，预备费变成 279,642.475 美元，采购额加预备费为 2,856,992.475 美元。",
        audit="原报价小计 2,713,000 美元，含 185,000 美元预付支持费且只计一次。核对资本成本表第 17 行、现金总额、三年费用、单位成本、收支平衡点和资金缺口。两版只改变原报价预备费的计提范围，混合与云方案不变。",
    )


def _weights(docs, source):
    with readonly(source / "supplier_performance.db") as db:
        check(
            db.execute("SELECT count(*) FROM purchase_orders").fetchone() == (120,),
            "PO source",
        )
    final, brief, w, _ = (t.splitlines() for t in docs.values())

    def get(n):
        return json.loads(w[n - 1])

    weights = [int(get(80 + n)["B" + str(n)].strip("%")) for n in range(11, 16)]
    check(
        weights == [30, 25, 20, 15, 10] and "accuracy 25%" in brief[137],
        "declared weights",
    )
    outputs = []
    for right in (True, False):
        edits = {}
        alt = (13, 14) if right else (14, 13)
        totals = []
        for n in range(19, 24):
            row = get(n + 79)
            raw = [row[k + str(n)] for k in "GHIJLM"]
            otd, accuracy, contract, actual, issues, yoy = raw
            ratios = [
                otd,
                accuracy,
                min(1, contract / actual),
                1 - issues,
                max(0, min(1, 0.5 + 2.5 * yoy)),
            ]
            target = n + 8
            record = get(n + 86)
            check(record["A" + str(target)] == row["A" + str(n)], "supplier")
            expr = [
                f"G{n}",
                f"H{n}",
                f"MIN(1,I{n}/J{n})",
                f"(1-L{n})",
                f"MAX(0,MIN(1,0.5+2.5*M{n}))",
            ]
            for col, factor, ref, ratio in zip(
                "BCDEF", expr, [11, 12, *alt, 15], ratios, strict=True
            ):
                record[f"{col}{target}"] = _formula(
                    f"{factor}*VALUE($B${ref})*100",
                    round(ratio * weights[ref - 11], 10),
                )
            raw_sum = sum(
                Decimal(str(record[f"{c}{target}"]["cache"])) for c in "BCDEF"
            )
            total = float(raw_sum.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))
            record[f"G{target}"] = _formula(f"ROUND(SUM(B{target}:F{target}),1)", total)
            edits[2, n + 86] = compact(record)
            totals.append(total)
        check(
            totals
            == (
                [93.3, 75.4, 82.7, 93.7, 86.2]
                if right
                else [92.6, 75.9, 83.5, 93.1, 85.6]
            ),
            "score recalculation",
        )
        score = get(87)
        score.update(A7=str(totals[2]), D7=str(totals[4]), J7=str(max(totals)))
        edits[2, 87] = compact(score)
        for n, k in ((35, 2), (36, 4)):
            row = get(n + 77)
            row[f"E{n}"] = row[f"E{n}"].replace(str(row[f"C{n}"]), str(totals[k]))
            row[f"C{n}"] = _formula(f"G{27+k}", totals[k])
            edits[2, n + 77] = compact(row)
        for i, lines in enumerate([final, brief]):
            for n, text in enumerate(lines, 1):
                for old, new in zip(
                    [93.3, 75.4, 82.7, 93.7, 86.2], totals, strict=True
                ):
                    text = re.sub(
                        r"(?<!\d)" + re.escape(str(old)) + r"(?![\d%])", str(new), text
                    )
                if text != lines[n - 1]:
                    edits[i, n] = text
        out = carried(docs, edits)
        lines = list(out.values())[2].splitlines()
        for n in range(27, 32):
            record = json.loads(lines[n + 77])
            refs = [
                int(re.search(r"VALUE\(\$B\$(\d+)\)", record[c + str(n)]["formula"])[1])
                for c in "BCDEF"
            ]
            check(
                [weights[i - 11] for i in refs]
                == ([30, 25, 20, 15, 10] if right else [30, 25, 15, 20, 10]),
                "live weights",
            )
        if not right:
            check(
                not re.search(
                    r"(?<!\d)(93\.3|75\.4|82\.7|93\.7|86\.2)(?![\d%])",
                    "\n".join(list(out.values())[:2]),
                ),
                "old scores",
            )
        outputs.append(out)
    return *outputs, dict(
        title="五项权重写对后，综合分也按这些权重算了吗？",
        standard="准时交付 30%、订单准确率 25%、实际交期与合同对比 20%、质量问题率 15%、支出同比趋势 10%。本项核对综合分权重，排名另评。",
        positive="五家供应商的交期得分都乘以 20%，质量得分都乘以 15%。Republic National 为 82.7 分，Winebow 为 86.2 分。",
        negative="说明和表头仍列原权重，计算时却对调了交期与质量的引用。交期按 15%、质量按 20%，两家得分分别变为 83.5 和 85.6。",
        audit="两版沿用原始五家供应商指标，按工作簿评分规则补充五项分数的实际公式，核对每行权重、总分、摘要、续约建议及备忘录。五项始终合计 100%，供应商排序与续约方向均未改变。",
    )


def build(uid, docs, source):
    """Keep frozen material unchanged. Return paired text snapshots and reviewer notes."""
    return {"B47": _steel, "B30": _budget, "B11": _weights}[uid](docs, source)
