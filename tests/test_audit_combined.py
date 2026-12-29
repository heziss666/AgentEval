"""Offline checks for the merged review. Private archives are optional."""

from collections import Counter
import json

import pytest

from agenteval import clarify, study
from scripts import audit_combined as audit


def test_early_materials_cover_each_available_judge_round_once():
    facts, verdicts, rules, pending = audit.parse()
    originals = {f"H{i:02}" for i in range(1, 25)} | {
        f"P{i:02}" for i in range(1, 29) if i != 15
    }
    copies = {f"VH{i:02}" for i in range(1, 21)} | {f"VN{i:02}" for i in range(1, 11)}
    assert set(facts) == originals | copies
    assert audit.MISSING == {"P02q2", "P12q2", "P16q1"}
    expected = {uid + model + rnd for uid in facts for model in "dkq" for rnd in "12"}
    assert set(verdicts) == expected - audit.MISSING
    assert len(verdicts) == 303 + 180
    for grade, leaf, note in verdicts.values():
        assert grade in audit.QUALITY and note
        assert (leaf in audit.FINDINGS) if grade in "!>~:-" else not leaf
    assert len(rules) == 61
    assert {key.split(".")[0] for key in rules} == set("BGIDRMSFT")
    for rule in rules.values():
        assert bool(rule["risk"]) == (rule["status"] != "暂无建议")
    assert set(pending) == set(clarify._PENDING) <= set(facts)
    assert all(len(fields) == 3 and all(fields) for fields in pending.values())


@pytest.mark.parametrize(
    "extra",
    [
        "C|P01|重复样本",
        "V|P01|k1,d2|+||已记录其中一轮",
        "V|P02|q2|+||缺判不能补上",
        "V|P01|q1|!||缺错因",
        "V|P01|q1|!|无此类别|无法归类",
        "V|P01|q1|+||",
        "R|B.01.01|暂无建议||意图|重复条件||",
        "R|B.01.02|待澄清||意图|缺风险分类||",
        "H|P01|重复复审|背景|边界",
    ],
)
def test_parse_rejects_invalid_or_duplicate_records_across_files(tmp_path, extra):
    first, second = tmp_path / "first.txt", tmp_path / "second.txt"
    first.write_text(
        "C|P01|事实\nV|P01|d1,d2|+||核实\n"
        "R|B.01.01|暂无建议||意图|原因||\nH|P01|问题|背景|边界\n",
        encoding="utf-8-sig",
    )
    second.write_text(extra, encoding="utf-8")
    assert set(audit.parse([first])[1]) == {"P01d1", "P01d2"}
    with pytest.raises(ValueError):
        audit.parse([first, second])


def test_evidence_matches_actual_file_text_and_range():
    docs = {"a.txt": "甲", "b.txt": "乙\n丙"}
    item = dict(file="part-2", line_start=1, line_end=2, quote="乙\n丙")
    for name in ("part-2", "b.txt"):
        links, raw = audit.evidence({"evidence": [dict(item, file=name)]}, docs, "x")
        assert links == [["1.1", "乙"], ["1.2", "丙"]]
        assert raw == []
    for change in (dict(quote="甲"), dict(line_start=0), dict(line_end=3)):
        with pytest.raises(ValueError):
            audit.evidence({"evidence": [item | change]}, docs, "x")


def test_recovered_citations_keep_original_refs_without_repeating_lines(monkeypatch):
    docs = {"a.txt": "甲\n\n丙"}
    value = dict(
        decision="PASS",
        response_ids=["previous", "current"],
        citation_issues={"invalid": True},
        evidence=[dict(file="a.txt", line_start=1, line_end=1, quote="甲")],
    )
    raw = ["0:1", "0:2", "0:3", "0:3", "0:9"]
    reply = dict(criterion_id="x", decision="PASS", refs=raw)

    def read(response_id, key, files):
        assert (response_id, key, files) == ("current", "x", docs)
        answer = {"message": {"content": json.dumps(reply)}}
        return {}, json.dumps({"choices": [answer]}).encode()

    monkeypatch.setattr(audit.judge_archive, "read", read)
    assert audit.evidence(value, docs, "x") == ([["0.1", "甲"], ["0.3", "丙"]], raw)
    for key, decision in (("other", "PASS"), ("x", "FAIL")):
        reply.update(criterion_id=key, decision=decision)
        with pytest.raises(ValueError):
            audit.evidence(value, docs, "x")


def test_reader_rejects_missing_partial_and_stale_archives(tmp_path, monkeypatch):
    monkeypatch.setattr(study, "CACHE", tmp_path)
    monkeypatch.setattr(study, "audit_sources", lambda: "current")
    assert study.current_audit() == {}
    for merged, digest in ((False, "current"), (True, "old"), (True, "")):
        payload = {"revision": {"merged": merged, "sourceHash": digest}}
        (tmp_path / "combined-audit.json").write_text(
            json.dumps(payload), encoding="utf-8"
        )
        assert study.current_audit() == {}


def test_reasoning_errors_and_reference_misses_are_different_counts():
    base = dict(key="X.01.01", expected="PASS", actual="FAIL", hit=False)
    issue = dict(grade="!", finding={"detail": "x"})
    rows = [
        dict(base, **issue, actual="PASS", hit=True),
        dict(base, **issue),
        dict(base, grade="=", finding=None),
        dict(
            base, key="X.01.02", expected="FAIL", actual="PASS", grade="?", finding=None
        ),
    ]
    stats = audit.stats(rows)
    assert stats["判词数"] == 4 and stats["涉及独立条件"] == 2
    assert stats["误拒"] == 2 and stats["误放"] == 1
    assert stats["可核查问题"] == 2 and stats["符合参考但依据有问题"] == 1


@pytest.mark.skipif(not audit.DEST.is_file(), reason="需要本机合并核查归档")
def test_combined_archive_uses_unique_replies_and_criteria():
    data = study.current_audit()
    assert data, "合并归档与当前核查材料不符"
    rows, criteria = data["rows"], data["criteria"]
    ids = {r["id"] for r in rows}
    assert len(rows) == len(ids) == 330 + 483
    assert len({(r["code"], r["judge"], r["round"]) for r in rows}) == len(rows)
    assert len(data["missing"]) == 3
    assert {r["id"] for r in data["missing"]} == audit.MISSING
    assert ids.isdisjoint(audit.MISSING)
    assert Counter(r["source"] for r in rows) == {"原件": 447, "副本": 366}
    assert Counter(r["judge"] for r in rows) == {
        "DeepSeek": 272,
        "Kimi": 272,
        "Qwen": 269,
    }
    assert {r["key"] for r in rows} == set(criteria)
    assert len(criteria) == 48 + 61
    assert len({key.split(".")[0] for key in criteria}) == 17
    assert Counter(g["dim"] for g in criteria.values() if g["dim"]) == dict.fromkeys(
        ("证据充分性", "部分满足", "隐含关联", "等价表达", "矛盾证据"), 6
    )
    assert data["stats"]["全部"]["所有"] == audit.stats(rows)
    assert {r["code"] for r in rows} == set(data["cases"])
    assert sum(r["code"] == "29F" for r in rows) == 6
    assert [
        r["id"] for r in rows if r["id"].startswith("VN09") and r["supplement"]
    ] == ["VN09q1"]
    assert not data["pendingReviews"]
    assert set(data["reviewRequests"]) == set(clarify._PENDING)
    assert len({r["key"] for r in data["reviewRequests"].values()}) == 4
    assert Counter(
        c["referenceReview"]["relation"]
        for c in data["cases"].values()
        if "referenceReview" in c
    ) == {"与冻结参考一致": 5, "与冻结参考不同": 1, "人工保留意见": 1}
    for r in rows:
        assert r["actual"] in study.VALID and r["expected"] in study.VALID
        assert r["hit"] == (r["actual"] == r["expected"])
        assert bool(r["finding"]) == (r["grade"] in "!>~:-")
