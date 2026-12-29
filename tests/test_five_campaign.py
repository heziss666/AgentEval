"""Offline tests for the versioned three-batch regression."""

import pytest
from scripts import five_campaign as fc, report_five_campaign as rep


def revision():
    return {
        tag: dict(
            variant=tag,
            uid="B09" if tag in ("confirmed", "unresolved") else "B29",
            expected="FAIL" if tag in ("negative", "unresolved") else "PASS",
        )
        for tag in ("confirmed", "unresolved", "literal", "equivalent", "negative")
    }


def test_schedule_and_reuse():
    all_ids = sum(fc.NEW, ())
    assert len(set(all_ids)) == len(all_ids) == 12
    assert not set(fc.KEEP).intersection(all_ids)
    assert set(all_ids + fc.KEEP) == set(rep.IDS)
    first = revision()
    assert fc.order(first, 1) == fc.order(first, 2)[::-1]
    assert set(fc.order(first, 1)) == set(first)
    for uids in fc.NEW[1:]:
        examples = {
            u + e: dict(uid=u, expected=e) for u in uids for e in ("PASS", "FAIL")
        }
        a = fc.order(examples, 1)
        assert a == fc.order(examples, 2)[::-1]
        assert {examples[k]["uid"] for k in a[:5]} == set(uids)
        assert len(a) == len(set(a)) == 10


def test_two_positives_share_a_single_negative():
    cases = revision()
    good = {s: dict(decision=c["expected"]) for s, c in cases.items()}
    bad = dict(good, negative=dict(decision="PASS", citation_issues=["line"]))
    result = rep.summarize(cases, [bad, bad])
    assert (result["correct"], result["n"], result["fp"], result["alerts"]) == (
        8,
        10,
        2,
        2,
    )
    assert result["twice"] == ["B09"] and result["both_wrong"] == ["negative"]
    changed = dict(good, equivalent=dict(decision="FAIL"))
    r = rep.summarize(cases, [good, changed])
    assert r["changed"] == ["equivalent"] and r["fn"] == 1 and r["twice"] == ["B09"]
    with pytest.raises(ValueError, match="分组不完整"):
        rep.summarize({s: c for s, c in cases.items() if s != "literal"}, [good, good])
    with pytest.raises(ValueError, match="有效判定"):
        rep.summarize(cases, [good, dict(good, literal=dict(decision="ERROR"))])


def test_offline_review_checks_before_any_paid_run(monkeypatch):
    cases = revision()
    monkeypatch.setattr(fc, "prepare", lambda stage: cases)
    monkeypatch.setattr("sys.argv", ["test", "2", "--run", fc.f.fp(cases)])
    monkeypatch.setattr(fc.triple, "read", lambda path: {})
    monkeypatch.setattr(
        fc.runner, "run", lambda *a, **kw: pytest.fail("must not schedule")
    )
    with pytest.raises(ValueError, match="前一批未执行"):
        fc.main()
    monkeypatch.setattr("sys.argv", ["test", "1", "--run", "old-stamp"])
    with pytest.raises(ValueError, match="复核版本"):
        fc.main()
