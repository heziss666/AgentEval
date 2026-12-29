"""No credentials or production data needed for these merge and billing checks."""

import pytest
from agenteval import study_cases as sc
from scripts import early_double as run
from scripts.report_early_double import tariff


def sample(label, key, uid, kind, expected):
    return dict(
        kind=kind,
        key=key,
        uid=uid,
        expected=expected,
        votes={
            name: [dict(decision=label), dict(decision=label)]
            for name in sc.MODELS.values()
        },
    )


def test_merge_uses_condition_keys_and_distinguishes_frozen_first_attempt():
    rows = [
        sample("PASS", "D.02.01", "VN09", "完整副本", "PASS"),
        sample("FAIL", "D.02.01", "VN10", "完整副本", "FAIL"),
        sample("PASS", "E.04.03", "B29", "五维", "PASS"),
        sample("PASS", "E.04.03", "B29", "五维", "PASS"),
        sample("FAIL", "E.04.03", "B29", "五维", "FAIL"),
        sample("FAIL", "E.04.03", "B29", "旧版", "PASS"),
        sample("PASS", "D.02.01", "N09", "早期片段", "FAIL"),
    ]
    rows[0]["originalError"] = {"Qwen": {"decision": "ERROR"}}
    rows[0]["votes"]["Qwen"][0]["citation_issues"] = {"引用超过 8 条": 1}
    assert sc.early_stats(rows)["完整副本"]["Qwen"]["n"] == 1
    assert not sc.double_stats(rows)  # Incomplete global release.
    stat = sc.double_stats(rows, selected="D")["combinedStats"]["Qwen"]
    assert (stat["perfect"], stat["groups"], stat["n"], stat["paired"]) == (2, 2, 10, 5)
    rows[0]["votes"]["Qwen"][1]["decision"] = "FAIL"
    stat = sc.double_stats(rows, selected="D")["combinedStats"]["Qwen"]
    assert (stat["perfect"], stat["stable"], stat["changed"], stat["fn"]) == (
        1,
        4,
        1,
        1,
    )
    rows[0]["votes"]["Qwen"].pop()
    assert not sc.double_stats(rows, selected="D")


def test_schedule_no_duplicate_even_for_shared_repair_id():
    jobs = [
        (m, *job)
        for m in run.MODELS
        for job in run.schedule(dict(model=m, order=["VN09", "VN10"]))
    ]
    assert jobs.count(run.REPAIR) == 1
    assert len(set(jobs)) == len(jobs) == 7
    assert [s for m, r, s in jobs if m == "qwen" and r == 2] == ["VN10", "VN09"]


def test_advisory_does_not_replace_the_strict_snapshot(monkeypatch):
    original = {"decision": "ERROR", "attempts": ["ValueError"]}
    monkeypatch.setattr(run, "_binding", lambda *args: ("ident", "K", {}, {}, original))

    def reply(ident, key, docs, advisory_refs=False):
        if not advisory_refs:
            raise ValueError("引用超过 8 条")
        return dict(
            suggestion="PASS",
            basis="evidence",
            reason="原件列全了",
            citation_issues={"引用超过 8 条": 1},
        )

    monkeypatch.setattr(run.line_api, "replay", reply)
    args = ({"value": original}, "qwen", 1, "VN09", {}, {})
    result = run.read_vote(*args)
    assert result["decision"] == "PASS" and result["strict_decision"] == "ERROR"
    assert original["decision"] == "ERROR" and "citation_issues" not in original
    monkeypatch.setattr(run.line_api, "replay", lambda *a, **kw: {"suggestion": "FAIL"})
    with pytest.raises(ValueError):
        run.read_vote(*args)


def test_reject_stale_or_partial_index(monkeypatch):
    cases = {"VN09": {"input_hash": "hash"}}
    source = {
        m: {"VN09": {"decision": "ERROR" if m == "qwen" else "PASS"}} for m in sc.MODELS
    }
    digest = run.d.fingerprint
    monkeypatch.setattr(run.f, "HASH", digest(cases))
    row = {"input_hash": "hash", "decision": "PASS"}
    index = {
        "version": 1,
        "corpus": digest(cases),
        "second": {m: {"VN09": row} for m in sc.MODELS},
        "repair": {"VN09": row},
        "baseline": {m: digest(source[m]) for m in sc.MODELS},
    }
    package = {"data": index, "fingerprint": digest(index)}
    assert sc.repeat_index(package, cases, source) == index
    source["kimi"]["VN09"]["reason"] = "changed"
    assert not sc.repeat_index(package, cases, source)
    del source["kimi"]["VN09"]["reason"]
    del index["second"]["kimi"]["VN09"]
    package["fingerprint"] = digest(index)
    assert not sc.repeat_index(package, cases, source)


def test_peak_vs_offpeak_beijing():
    assert tariff("deepseek", "2026-12-21T01:30:00+00:00") == (9, 0.3, 27)
    assert tariff("deepseek", "2026-12-21T10:01:00+00:00") == (4.5, 0.15, 13.5)
