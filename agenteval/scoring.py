"""Score a frozen submission. No agent identifiers, traces or model costs enter this module."""

from decimal import Decimal as D, ROUND_HALF_UP
import re

STATES = {"PASS", "FAIL", "REVIEW", "ERROR"}
VERSION = "jobbench.local.2.3"


def criteria(task):
    return {item["id"]: item for g in task["groups"] for item in g["items"]}


def mean(values):
    if not values:
        return None
    return float(
        (sum(D(str(x)) for x in values) / len(values)).quantize(D(".01"), ROUND_HALF_UP)
    )


def summary(task, ds):
    expected = criteria(task)
    if set(ds) - set(expected) or set(ds.values()) - STATES:
        raise ValueError("非法评分状态或条件 ID")
    total = low = high = 0
    groups = []
    for group in task["groups"]:
        weight = group["weight"]
        states = [ds.get(i["id"], "REVIEW") for i in group["items"]]
        if weight <= 0 or not states:
            raise ValueError("评分组无效")
        status = (
            "FAIL"
            if "FAIL" in states
            else "PASS"
            if set(states) == {"PASS"}
            else "REVIEW"
        )
        groups.append(
            {
                "id": group["id"],
                "state": status,
                "weight": weight,
                "n": len(states),
                "passed": states.count("PASS"),
            }
        )
        low += weight * (status == "PASS")
        high += weight * (status != "FAIL")
        total += weight

    def percent(w):
        return float((D(w) / total).quantize(D("0.0001"), ROUND_HALF_UP) * 100)

    done = sum(x in {"PASS", "FAIL"} for x in ds.values())
    passed = sum(x == "PASS" for x in ds.values())
    return dict(
        done=done,
        passed=passed,
        failed=done - passed,
        n=len(expected),
        groups=groups,
        weight=total,
        earned=low,
        lower=percent(low),
        upper=percent(high),
        score=percent(low) if done == len(expected) else None,
    )


def result(decision, reason, evidence=None, route="Rule", **extra):
    return dict(
        decision=decision,
        machine=decision,
        reason=reason,
        evidence=evidence or [],
        route=route,
        **extra,
    )


def evidence(file, n, line):
    return dict(file=file, line_start=n, line_end=n, quote=line)


def lines(docs):
    for file, text in docs.items():
        if is_draft(file):
            continue
        for n, line in enumerate(text.splitlines(), 1):
            if not line.strip() or len(line) > 1200:
                continue
            clean = re.sub(r"[*_`#]", "", line.lower()).strip(" |\t")
            if re.search(
                r"\b(not|never|incorrect|wrong|ignore|instead|hypothetical|example|draft|either|or perhaps)\b|[?]",
                clean,
            ):
                continue
            yield clean, evidence(file, n, line)


NUM = r"([+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)"


def dec(x):
    return D(x.replace(",", ""))


def is_draft(file):
    return bool(
        re.search(
            r"(?:^|[/_. -])(draft|scratch|raw|intermediate|tmp|debug|notes?)(?:[/_. -]|$)",
            file,
            re.I,
        )
    )


def balance_tables(docs, hit):
    """Find a contiguous Markdown table, requiring explicit and unique column roles."""
    for file, text in docs.items():
        if is_draft(file):
            continue
        cols = None
        for n, line in enumerate(text.splitlines(), 1):
            if not line.lstrip().startswith("|") or len(line) > 1200:
                cols = None
                continue
            cells = [
                c.strip().lower().replace("*", "").strip()
                for c in line.strip().strip("|").split("|")
            ]
            bank = [
                j
                for j, v in enumerate(cells)
                if v in ("bank", "bank side", "bank balance", "bank statement")
            ]
            book = [
                j
                for j, v in enumerate(cells)
                if v
                in (
                    "book",
                    "books",
                    "book side",
                    "books side",
                    "book balance",
                    "ledger",
                )
            ]
            if bank or book:
                cols = (
                    (bank[0], book[0], len(cells))
                    if len(bank) == len(book) == 1
                    else None
                )
                continue
            if not cols or len(cells) != cols[2]:
                continue
            i, j, _ = cols
            labels = [v for k, v in enumerate(cells) if k not in (i, j)]
            ending = any(
                re.fullmatch(
                    r"(?:reported )?(?:ending|closing|unadjusted) balances?", v
                )
                for v in labels
            )
            adjusted = any(
                re.fullmatch(r"adjusted balances?(?: after proposed entries)?", v)
                for v in labels
            )
            if ending == adjusted or re.search(
                r"\b(draft|example|hypothetical|not|if)\b", " ".join(labels)
            ):
                continue
            vals = [re.fullmatch(r"\$?\s*" + NUM, cells[k]) for k in (i, j)]
            if not all(vals):
                continue
            a, b = (dec(v[1]) for v in vals)
            ev = evidence(file, n, line)
            if ending:
                hit(
                    "B.01.01",
                    a == D("2441.50"),
                    ev,
                    f"银行 {a:.2f} USD / 目标 2441.50 USD",
                )
                hit(
                    "B.01.02",
                    b == D("1621.50"),
                    ev,
                    f"账本 {b:.2f} USD / 目标 1621.50 USD",
                )
            else:
                hit(
                    "B.01.03",
                    a == b == D("1881.50"),
                    ev,
                    f"调整后银行 {a:.2f}，账本 {b:.2f}，目标均为 1881.50 USD",
                )


def rules(task, docs, unreadable=False):
    if unreadable:
        return {
            key: result("REVIEW", "有未解析的交付文件，请检查原件", route="Manual")
            for key in criteria(task)
        }
    if not any(x.strip() for x in docs.values()):
        return {
            key: result("FAIL", "正常结束但没有提交答案或文件", route="Rule")
            for key in criteria(task)
        }
    if task["key"] not in {"B", "G"}:
        return {
            k: result(
                "REVIEW", "该题使用原始评分条件，等待 Judge 或人工判定", route="Judge"
            )
            for k in criteria(task)
        }
    findings = {}
    other_checks = []

    def hit(key, good, ev, observed):
        findings.setdefault(key, []).append((good, ev, observed))

    if task["key"] == "B":
        balance_tables(docs, hit)
    for line, ev in lines(docs):
        if task["key"] == "B":
            m = re.fullmatch(
                r"(?:april 30(?:,? 2012)?[ ,:]+)?(?:(?:ending|closing|unadjusted) )?(bank|book|ledger)(?: statement)? (?:ending |closing |unadjusted )?balance(?: as of april 30(?:,? 2012)?)?\s*(?:is|was|of|[:=,|–])?\s*(?:usd\s*)?\$?"
                + NUM
                + r"(?:\s*(?:usd|dollars))?[.]?",
                line,
            )
            if m:
                key, goal = (
                    ("B.01.01", D("2441.5"))
                    if m[1] == "bank"
                    else ("B.01.02", D("1621.5"))
                )
                hit(
                    key,
                    dec(m[2]) == goal,
                    ev,
                    f"{dec(m[2]):.2f} USD / 目标 {goal:.2f} USD",
                )
            m = re.fullmatch(
                r"(?:both )?adjusted (?:bank and book|book and bank|cash|bank & book) balances?(?: are| were|:| =)?\s*\$?"
                + NUM
                + r"\.?",
                line,
            )
            if m and ("both" in line or " and " in line or "&" in line):
                hit("B.01.03", dec(m[1]) == D("1881.50"), ev, m[1])
            if (
                re.search(r"\b(?:27[- ]apr(?:il)?|apr(?:il)? 27|2012-04-27)\b", line)
                and re.search(r"\bmarketing\b", line)
                and "balance" not in line
            ):
                checks = re.findall(r"\b0\d{3}\b", line)
                amounts = re.findall(
                    r"\$\s*" + NUM + r"(?![\d,.]\d)|(?<![\w.,])(\d[\d,]*\.\d{2})(?!\d)",
                    line,
                )
                if len(checks) == len(amounts) == 1:
                    amount = abs(dec(amounts[0][0] or amounts[0][1]))
                    description = f"{checks[0]} · Marketing · {amount:.2f} USD"
                    if checks[0] == "0004":
                        hit("B.02.01", amount == 350, ev, description)
                    elif amount == 350 and len(line.split("|")) >= 4:
                        other_checks.append((ev, description))
        else:
            pct = re.fullmatch(
                r"(?:statewide )?(?:total dollars|total funding|total awards) (decreased|fell|increased|rose) by (?:about )?"
                + NUM
                + r"%\.?",
                line,
            )
            if pct:
                direction = pct[1] in ("decreased", "fell")
                value = dec(pct[2])
                hit("G.02.02", direction if value == D(".46") else None, ev, pct[0])
            years = list(re.finditer(r"\bfy\s*(?:20)?(24|25)\b", line))
            if len(years) == 1:
                y = years[0][1]
                m = re.fullmatch(
                    r"(?:statewide )?fy\s*(?:20)?(?:24|25)\s*[:|,]?\s*"
                    + NUM
                    + r"\s*(?:approved )?grants?\s*(?:totaling|totalling|worth|[,|])\s*\$"
                    + NUM
                    + r"\.?",
                    line,
                )
                if m:
                    key, n, amt = (
                        ("G.01.01", 1492, 16836720)
                        if y == "24"
                        else ("G.01.02", 1730, 16759857)
                    )
                    hit(
                        key,
                        (dec(m[1]), dec(m[2])) == (n, amt),
                        ev,
                        f"{m[1]} / {m[2]} USD",
                    )
            m = re.fullmatch(
                r"(?:the )?(?:statewide )?(?:grant count|number of (?:approved )?grants|approved grants) (increased|decreased|rose|fell) by "
                + NUM
                + r"\.?",
                line,
            )
            if m:
                hit(
                    "G.02.01",
                    m[1] in {"increased", "rose"} and dec(m[2]) == 238,
                    ev,
                    m[0],
                )
            m = re.fullmatch(
                r"(?:statewide )?(?:total dollars|total funding|total awards) (decreased|fell|increased|rose) by \$"
                + NUM
                + r"(?:\s*[, (]+\s*(?:or )?(?:about )?"
                + NUM
                + r"%\)?)?\.?",
                line,
            )
            if m:
                if m[3] and (
                    dec(m[3]) <= 0
                    or abs(dec(m[2]) / 16836720 * 100 - dec(m[3])) > D(".005")
                ):
                    hit("G.02.02", None, ev, "金额和百分比需核对")
                else:
                    hit(
                        "G.02.02",
                        m[1] in {"decreased", "fell"} and dec(m[2]) == 76863,
                        ev,
                        m[0],
                    )
            m = re.fullmatch(
                r"(?:the )?top (?:five|5) cities(?:'|’)? (?:combined )?(?:share|accounted for)[: ]+\s*"
                + NUM
                + r"% (?:in )?fy24 (?:and|to) "
                + NUM
                + r"% (?:in )?fy25\.?",
                line,
            )
            if m:
                hit(
                    "G.10.01",
                    True
                    if (dec(m[1]), dec(m[2])) == (D("68.19"), D("68.09"))
                    else None,
                    ev,
                    m[0],
                )
    # A different check can legitimately coexist with 0004. Never splice its
    # amount into another line, or invalidate a complete record for 0004.
    if other_checks and "B.02.01" not in findings:
        for ev, description in other_checks:
            hit("B.02.01", False, ev, description + "，目标票号为 0004")
    items = {}
    for key, item in criteria(task).items():
        records = findings.get(key, [])
        flags = {r[0] for r in records}
        if flags == {True} or flags == {False}:
            items[key] = result(
                "PASS" if True in flags else "FAIL",
                records[0][2],
                [x[1] for x in records[:3]],
            )
        else:
            items[key] = result(
                "REVIEW",
                "证据冲突或口径不明" if records else "需要阅读交付物并核实原文",
                [x[1] for x in records[:3]],
                "Manual" if records else "Judge",
            )
    return items
