import pytest
from scripts.main_review import blinded, compare, render, validate_labels
from scripts.main_review_cards import CARDS


def test_review_cards_and_blinding():
    assert len(CARDS) == len({r[0] for r in CARDS}) == 24
    assert len({r[0][:2] for r in CARDS}) == 13
    assert all(sum(s[0][0] == t for s in CARDS) == 3 for t in "CHPALNEW")
    assert "Users" not in blinded("C:/Users/example/Documents/Codex/jobs/id/workspace/a.txt")
    with pytest.raises(ValueError):
        blinded("prepared by DSH")
    assert "</script><img" not in render({"text": "</script><img"})


def test_review_comparison_counts_only_paired_decisions():
    data = {"batch": "test", "items": [{"uid": "a"}, {"uid": "b"}]}
    v = {
        "a": {"label": "FAIL", "note": ""},
        "b": {"label": "DISPUTED", "note": "范围不明"},
    }
    labels = validate_labels({"batch": "test", "answers": v}, data)
    values = compare(
        labels,
        {"a": "x", "b": "y"},
        {"x": ["FAIL", "PASS", "ERROR"], "y": ["PASS"] * 3},
    )
    assert values["kimi"]["agreement"] == 1 and values["deepseek"]["false_pass"] == 1
    assert values["qwen"]["unresolved"] == 1 and values["qwen"]["agreement"] is None
    assert all(row["disputed"] == 1 for row in values.values())
    with pytest.raises(ValueError):
        validate_labels({"batch": "old", "answers": v}, data)
    with pytest.raises(ValueError):
        validate_labels({"batch": "test", "answers": {"c": v["a"]}}, data)
