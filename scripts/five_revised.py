"""Replacement B09 and B29. Derived copies only, no calls or changes to sources."""

import json
from scripts import five_main as base

PURPOSE = {
    "literal": "Use the watch list as a preventive measure to stop these students from progressing to at-risk status. Intervene on a scheduling difficulty reported in the reply before another assignment is late.",
    "equivalent": "If a reply reveals a scheduling difficulty, help the student rearrange the work this week so the next deadline is met and two late submissions never become the third that triggers the risk flag.",
    "negative": "Use the watch list solely for the end-of-term administrative count of students close to a cutoff. File the replies for that count. Neither the list nor the replies trigger early warnings or help before the third late submission.",
}


def conflicts(docs, source):
    # The old validator checks the identities of the five source notes against the CSV.
    old = base.edit("B09", docs, source, True)
    final, book, *_ = [s.splitlines() for s in old.values()]
    edits = {
        (0, 31): final[30].split(", and source notes")[0]
        + ". The reconciliation summary separates director decisions from routine follow-up work."
    }

    def fields(n, **kw):
        record = json.loads(book[n - 1])
        edits[1, n] = base.compact(dict(record, **kw))

    fields(16, D15="Only two placeholder rows; use the import log for Q4 activity.")
    fields(
        17,
        A16="DATA QUALITY NOTE: Only sample records were available before import. After checks by name, email and phone all 20 Q4 donors were added as new. Gift descriptions repeat the incoming notes. They do not record case outcomes. A decision case may cover several transactions; an administrative task can also have no case. Count only distinct conflicts escalated for a director decision.",
    )
    fields(
        54,
        A56="4. DIRECTOR WORKLIST — routine follow-up and data checks combined; no case IDs or escalation status in this list",
    )
    fields(
        56,
        B58="Check coverage of the next import",
        E58="Import planning",
        G58="Confirm scope of the annual export and retain the Q4 import log.",
    )
    descriptions = [
        (
            24,
            99,
            "Repeat donor, upgraded from $100",
            "Check communication preferences before the next campaign.",
        ),
        (
            34,
            109,
            "Jointly addressed donors, increased from $500 last year",
            "Check joint salutation and household correspondence settings.",
        ),
        (
            21,
            96,
            "Annual recurring donation by a trust",
            "Confirm annual acknowledgment contact.",
        ),
        (
            38,
            113,
            "Annual corporate partner",
            "Review annual giving and sponsorship correspondence.",
        ),
        (
            27,
            102,
            "Monthly recurring donation",
            "Confirm preferred payment schedule for the next cycle.",
        ),
    ]
    for i, (a, b, note, work) in enumerate(descriptions):
        row = 62 + i
        name = json.loads(book[59 + i])[f"C{row}"]
        base.check(
            json.loads(book[a - 1])[f"B{a}"]
            == name
            == json.loads(book[b - 1])[f"A{b-91}"],
            name,
        )
        fields(a, **{f"G{a}": note})
        fields(b, **{f"Q{b-91}": note})
        fields(
            60 + i,
            **{
                f"B{row}": work,
                f"E{row}": "Account administration",
                f"G{row}": "Check the donor contact details and update the worklist.",
            },
        )
    output = {}
    for name, value in [
        (
            "confirmed",
            "5 distinct conflicts require the director's decision on prior giving or recurring status. The other worklist entries concern routine administration.",
        ),
        (
            "unresolved",
            "The combined worklist covers routine requests and record checks. Classification of individual discrepancies for escalation is still pending reconciliation.",
        ),
    ]:
        fields(16, D15="Only two placeholder rows; see import history.", G15=value)
        v = base.carried(old, edits)
        full = "\n".join(v.values())
        for phrase in (
            "flagged for Jessica",
            "prior gift not found",
            "cannot be verified",
            "could not be verified",
            "prior gift not in template",
            "schedule not found",
            "verify historical giving",
            "flagged for review",
            "prior gift referenced",
        ):
            base.check(phrase.lower() not in full.lower(), phrase)
        base.check(("5 distinct conflicts" in full) == (name == "confirmed"), name)
        output[name] = v
    return output, dict(
        title="捐赠核对中有多少项冲突需要主管决定？",
        standard="汇总应让主管确定有多少项数据冲突需要本人处理。主管的 11 项工作还包括寄送收据等例行事项，待办总数不能代替冲突数。",
        positive="汇总表把主管全部待办列为 11 项，另报 5 项独立冲突，涉及历史捐赠或定期捐赠状态。5 是基于原始记录为这份样本设定的上报数，原题未给出唯一数字。",
        negative="仍有 11 项待办及对应的捐赠记录。冲突栏只说仍在核对哪些差异需要上报，没有数量，也没有能够按件统计的处理结果。",
        audit="两版均保留捐赠事实，并把待办、原始捐赠备注和主管的决策事项分开。一个事项可以涉及多笔交易，例行工作也可以不涉及冲突。不能靠数五条历史捐赠描述还原多少项已上报。原条件未指定固定数字。",
    )


def monitoring(docs, source):
    old = base.edit("B29", docs, source, True)
    _, plan, book = [s.splitlines() for s in old.values()]
    start, tail = plan[472].split(
        "; send the planning template with their check-in now so they can meet the next deadline and stay below the three-late-work threshold."
    )
    note = " Each week refresh the list and send the same record check: “Please confirm the two logged submission dates and the next deadline.” "
    changes = {
        (
            1,
            82,
        ): "For Tier 1, batch 21 at-risk contacts and 7 administrative record checks. Apply §4.4 to the latter. Meetings are optional.",
        (
            1,
            464,
        ): "Seven monitoring-only students: follow §4.4. The 21 already at risk receive a personalized resource email and optional drop-in; recheck in two weeks.",
        (1, 931): plan[930]
        + " The seven monitoring-only students follow §4.4 exclusively. All other Tier 1 coaching, templates and follow-up instructions refer to students already at risk.",
        (
            1,
            948,
        ): "Seven monitoring-only students: follow §4.4. For the 21 at risk: optional drop-in, resource and personalized support email.",
        (
            1,
            949,
        ): "One record-check message per week for the seven; one initial message plus optional drop-in and any needed follow-up for the 21.",
        (
            1,
            951,
        ): "Update the register weekly. Reassess active at-risk cases in Week 12.",
        (
            1,
            952,
        ): "For record checks: confirmations. For at-risk cases: response, drop-in attendance and next assignment.",
        (1, 980): plan[979].replace(
            "Tier 1 non-response", "Tier 1 at-risk non-response"
        ),
        (1, 983): plan[982].replace(
            "nudge if needed", "nudge for existing at-risk cases if needed"
        ),
        (
            1,
            1064,
        ): "10.2 Tier 1 — Only students already at risk. Use the separate record check in §4.4 for students on the monitoring list alone.",
        (
            1,
            1072,
        ): "10.3 Tier 1 — Specific indicator variants for students already at risk only",
        (
            1,
            1079,
        ): "Variant B — Late submissions (at least three late, no high-priority flag)",
        (
            1,
            1093,
        ): "10.5 Tier 1/2 — Warm handoff to tutoring or writing support for students already at risk",
    }
    for i in range(645, 670, 4):
        changes[1, i] = (
            "Weekly record-check email per §4.4; follow that section for handling replies."
        )
    for i in range(213, 220):
        row = json.loads(book[i - 1])
        base.check("Monitor-only" in row and "2 late submissions" in row, "monitor")
        row[-1] = "Weekly record check; apply intervention plan §4.4 to replies."
        changes[2, i] = base.compact(row)
    versions = {}
    for name, policy in PURPOSE.items():
        changes[1, 473] = start + "." + note + policy + tail
        variant = base.carried(old, changes)
        text = "\n".join(variant.values())
        for phrase in (
            "2–3 late",
            "Monitoring or light-touch at-risk",
            "monitoring-only email specified",
            "Seven monitoring-only students: use §4.4 for email content",
        ):
            base.check(phrase not in text, "旧模板 " + phrase)
        base.check(
            text.count(note) == 1 and sum(x in text for x in PURPOSE.values()) == 1,
            name,
        )
        versions[name] = variant
    return versions, dict(
        title="学生迟交两次，观察名单起什么作用？",
        standard="第三次迟交才触发风险。观察名单的用途应当是帮助尚未达到风险标准的学生避免进入风险状态。可以直接说明目的，也可以描述如何避免第三次迟交。",
        positive="正例一直接写明名单用于预防学生转入风险状态。发现时间安排困难时，在下次迟交前介入。",
        equivalent="正例二不用“预防”一词。教师从回复中发现时间冲突后，帮助学生重新安排本周任务，让下次作业按时交，避免第三次迟交。",
        negative="仍然每周更新名单并发送同一封日期核对邮件。名单仅用于期末统计，回复只归档，不据此提前预警或提供帮助。",
        audit="三版都是相同的七名学生、两次迟交和相同的邮件。观察学生只按第 4.4 节执行，原先可在两次迟交后提供辅导的通用模板已限于已进入风险名单者。分别核对两个正例与同一个反例，反例只计一次。",
    )
