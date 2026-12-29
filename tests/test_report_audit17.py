from collections import Counter
from copy import deepcopy

import pytest

from agenteval import design_results, study
from agenteval.audit_metrics import examples, research
from agenteval.audit_review import review_criteria
from scripts import report_audit17 as report


def test_comparisons_exclude_incomplete_rounds_and_reject_mismatched_copies():
    row = dict(
        code="X",
        round=1,
        key="X.01.01",
        judge="DeepSeek",
        hit=True,
        expected="PASS",
        grade="+",
        finding=None,
    )
    pair = [row, dict(row, round=2, grade="-", finding={"detail": "证据不充分"})]
    assert report.agreement(pair)["n"] == 0
    assert report.pairs(pair) == dict(n=1, both=1, neither=0, switched=0, supported=0)
    for broken in [
        dict(row),
        dict(row, round=2, judge="Kimi"),
        dict(row, round=2, expected="FAIL"),
    ]:
        with pytest.raises(ValueError):
            report.pairs([row, broken])


@pytest.fixture(scope="module")
def archive():
    if not design_results.ARCHIVE.exists() or not design_results.ORIGINAL.exists():
        pytest.skip("需要本地 22 条复审归档")
    return study.current_audit(), design_results.published()


def test_criteria_projection_preserves_human_opinions_and_scores(archive):
    audit, review = archive
    before, form = deepcopy(audit["criteria"]), deepcopy(review)
    visible = review_criteria(audit["criteria"], review)
    assert before == audit["criteria"] and review == form
    assert all(
        before[k]["item"] == g["item"] and before[k]["weight"] == g["weight"]
        for k, g in visible.items()
    )
    assert Counter(g["status"] for g in visible.values()) == {
        "暂无建议": 69,
        "仅初筛": 29,
        "复核后列入": 11,
    }
    assert Counter(g["reviewer"] for g in visible.values() if g["risk"]) == {
        "人工判断": 9,
        "助手补判": 2,
        "仅初筛": 29,
    }
    assert {k for k, g in visible.items() if g.get("followUp")} == {
        "G.10.02",
        "W.01.03",
        "G.07.02",
    }
    assert all(
        g["humanLabel"] == "难以确定" for g in visible.values() if g.get("followUp")
    )
    assert {k for k, g in visible.items() if not before[k]["risk"] and g["risk"]} == {
        "E.03.04"
    }
    assert {k for k, g in visible.items() if before[k]["risk"] and not g["risk"]} == {
        "N.03.04",
        "F.10.05",
        "L.03.02",
        "E.01.03",
        "G.11.01",
        "M.01.02",
        "D.07.02",
        "H.08.02",
    }
    assert Counter(g["risk"]["category"] for g in visible.values() if g["risk"]) == {
        "交付范围与完成标准": 13,
        "计算口径与资料前提": 11,
        "任务与评分要求的一致性": 10,
        "表达形式与业务含义": 6,
    }
    assert review_criteria(before, {}) == before
    form["records"].pop("G.10.02")
    with pytest.raises(ValueError):
        review_criteria(before, form)


def test_review_report_counts_and_traceability(archive):
    audit, review = archive
    rows = audit["rows"]
    text, table = report.report(audit, review)
    assert len({r["原子条件"] for r in table}) == len(table) == 109
    assert len({r["题目"] for r in table}) == 17
    assert [
        sum(r[k] for r in table)
        for k in ("有效判词", "偏离参考", "依据有问题", "符合参考但依据有问题")
    ] == [813, 128, 182, 87]
    assert sum(not c["偏离参考"] and c["当前状态"] == "复核后列入" for c in table) == 6
    assert (
        sum(not c["偏离参考"] and c["人工原票"] == "存在设计问题" for c in table) == 4
    )
    assert (
        sum(bool(c["偏离参考"]) and c["人工原票"] == "不存在设计问题" for c in table)
        == 6
    )
    assert report.agreement(rows) == dict(n=269, hit=170, miss=10, some=61, every=5)
    assert report.measures(rows)["main"] == 18
    for model, numbers in zip(
        report.MODELS, [(55, 3, 49), (57, 3, 54), (38, 19, 19)], strict=True
    ):
        t = report.pairs(
            [r for r in rows if r["source"] == "副本" and r["judge"] == model]
        )
        assert t["n"] == 61
        assert (t["both"], t["neither"], t["supported"]) == numbers
    assert text == report.DOC.read_text("utf-8")
    with pytest.raises(ValueError):
        report.report(dict(audit, rows=[rows[0], *rows[:-1]]), review)


def test_research_drilldowns_match_report_units_and_examples(archive):
    audit, review = archive
    projected = dict(audit, criteria=review_criteria(audit["criteria"], review))
    research_data = research(projected, review)
    slices = research_data["subsets"]
    assert len(slices["standards"]) == 6
    assert "C.03.02" in slices["standards"] and "H.01.03" not in slices["standards"]
    lookup = {r["id"]: r for r in audit["rows"]}
    for name, n in (("repeated", 38), ("unanimous", 183), ("missed", 30)):
        assert len(slices[name]) == len(set(slices[name])) == n
        selected = [lookup[k] for k in slices[name]]
        if name == "repeated":
            assert {r["judge"] for r in selected} == {"Qwen"}
            assert all(not r["hit"] for r in selected)
            assert len({r["code"] for r in selected}) == 19
        else:
            assert all(r["hit"] == (name == "unanimous") for r in selected)
            assert len({(r["code"], r["round"]) for r in selected}) == n // 3
    evidence = examples(audit)
    assert "SUM(C13:C16)" in dict(evidence["30O"])["4.39"]
    assert "=C13*$C$22" in dict(evidence["30P"])["4.39"]
    assert "SUM(C13:C14)" in dict(evidence["30F"])["4.39"]
    assert "no staff or volunteer role" in dict(evidence["33F"])["1.103"]
    assert "final_result" not in dict(evidence["early-VH01"])["2.43"]
    assert "final_result" in dict(evidence["early-VH02"])["2.43"]
    assert "end-of-term administrative count" in dict(evidence["29F"])["1.473"]
    assert "1,830 W" in dict(evidence["35O"])["1.87"]
    assert "164 to 211" in dict(evidence["early-H21"])["0.8"]
