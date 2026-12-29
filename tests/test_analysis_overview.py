"""Reconcile the Judge overview with the local frozen review and voting archives."""

from collections import Counter

import pytest

from agenteval import audit_metrics, study


@pytest.fixture(scope="module")
def audit():
    if not (study.CACHE / "combined-audit.json").is_file():
        pytest.skip("需要本机合并判词核查归档")
    data = study.current_audit()
    assert data and len(data["rows"]) == 813
    return data


def test_reference_sources_count_cases_and_direct_reviews_count_replies(audit):
    profile = audit_metrics.reference_profile(audit)
    origins = profile["origins"]
    assert {k: sum(v.values()) for k, v in origins.items()} == {"原件": 99, "副本": 61}
    assert origins["原件"] == {
        "人工原判": 43,
        "人工盲评": 40,
        "人工复核": 7,
        "用户二次复核": 4,
        "助手补评": 3,
        "用户确认修订": 2,
    }
    assert origins["副本"] == {
        "设计者预设": 31,
        "实验预设 · 人工盲评一致": 28,
        "实验预设 · 盲评存疑，助手补评": 2,
    }
    assert profile["direct"] == 26
    assert Counter(r["source"] for r in audit["rows"] if r.get("human")) == {
        "原件": 18,
        "副本": 8,
    }


def test_comparable_replies_require_three_first_round_votes_on_same_original(audit):
    profile = audit_metrics.reference_profile(audit)
    ids = set(profile["replies"])
    selected = [r for r in audit["rows"] if r["id"] in ids]
    assert len(selected) == len(ids) == len(profile["replies"]) == 82 * 3
    assert all(r["source"] == "原件" and r["round"] == 1 for r in selected)
    assert {r["origin"] for r in selected} == {"人工盲评", "人工原判"}
    codes = {r["code"] for r in selected}
    assert len(codes) == 82
    # Qwen lacks round 1 for P16, but only round 2 for P02 and P12.
    assert "early-P16" not in codes and {"early-P02", "early-P12"} <= codes
    for model, hit, valid in [("DeepSeek", 78, 75), ("Kimi", 75, 73), ("Qwen", 58, 42)]:
        rows = [r for r in selected if r["judge"] == model]
        assert {r["code"] for r in rows} == codes
        summary = profile["comparable"][model]
        assert (summary["n"], summary["reject"]) == (82, 34)
        assert summary["hit"] == sum(r["actual"] == r["expected"] for r in rows) == hit
        assert summary["valid"] == sum(r["grade"] == "+" for r in rows) == valid


@pytest.mark.parametrize("field", ["origin", "key", "expected"])
def test_inconsistent_reference_rejected(audit, field):
    first, *rest = audit["rows"]
    with pytest.raises(ValueError, match="参考来源、条件或标签不一致"):
        audit_metrics.reference_profile({"rows": [{**first, field: "不一致"}, *rest]})


def _votes(samples):
    # Early samples use a unique UID. B29 shares its UID across two positive variants.
    return {
        (
            s["key"],
            s["uid"],
            s.get("variant") if s["uid"].startswith("B") else None,
            m,
            n,
        ): (s["expected"], s["dim"], v["decision"], v.get("citation_issues") or {})
        for s in samples
        if s["kind"] == "五维"
        for m, votes in s["votes"].items()
        for n, v in enumerate(votes, 1)
    }


def test_reliability_matches_reader_by_vote_round_and_citation(audit):
    reader = study.current_reader("")
    panel = audit_metrics.reliability_panel(audit)
    assert panel["stats"] == reader["combinedStats"]
    samples = panel["samples"]
    assert len(samples) == 61 and len({s["key"] for s in samples}) == 30
    assert Counter(s["dim"] for s in samples) == {
        "等价表达": 13,
        "证据充分性": 12,
        "部分满足": 12,
        "隐含关联": 12,
        "矛盾证据": 12,
    }
    votes = _votes(samples)
    assert len(votes) == 366
    assert votes == _votes(reader["cases"])
    assert votes == _votes(
        audit_metrics.reliability_panel({**audit, "rows": audit["rows"][::-1]})[
            "samples"
        ]
    )
    assert all(decision in {"PASS", "FAIL"} for _, _, decision, _ in votes.values())
    assert Counter(
        (m, uid, n, issue)
        for (_, uid, _, m, n), (_, _, _, issues) in votes.items()
        for issue in issues
    ) == {
        ("Qwen", "B11", 1, "引用超过 8 条"): 2,
        ("Qwen", "B19", 1, "行号越界"): 1,
        ("Qwen", "VH02", 2, "引用空行"): 1,
        ("Qwen", "VN09", 1, "引用超过 8 条"): 1,
        ("Qwen", "VN09", 2, "引用超过 8 条"): 1,
    }


def test_revisions_and_b29_shared_negative_counted_once(audit):
    samples = audit_metrics.reliability_panel(audit)["samples"]

    def variants(key):
        return sorted((s["variant"], s["expected"]) for s in samples if s["key"] == key)

    assert variants("E.04.03") == [
        ("equivalent", "PASS"),
        ("literal", "PASS"),
        ("negative", "FAIL"),
    ]
    assert variants("N.03.04") == [("confirmed", "PASS"), ("unresolved", "FAIL")]
    partial = [r for r in audit["rows"] if r["id"] != "29Fq1"]
    with pytest.raises(ValueError, match="双轮副本错位"):
        audit_metrics.reliability_panel({**audit, "rows": partial})
