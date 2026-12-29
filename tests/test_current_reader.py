import pytest

from agenteval import clarify, study


@pytest.mark.parametrize("ready", [True, False])
def test_public_reader_keeps_only_verified_current_cases(monkeypatch, ready):
    def build(key):
        assert key == "D"
        primary = dict(
            id="current",
            formal=[],
            scores=[
                dict(version="extra-001"),
                dict(version="confirmed", rows={"i": dict(prior={}, reviews=[1, 2])}),
            ],
            same=True,
        )
        return dict(
            tasks={"D": dict(default=[1, 0])},
            history=[[{"id": "old"}, primary], []],
            cases=[
                dict(kind="完整副本", dim="交付证据充分性", originalError={"Qwen": {}}),
                dict(kind="五维", dim="部分满足", stage=2),
                dict(kind="旧版"),
                dict(kind="早期片段"),
                dict(kind="单独补评"),
                dict(kind="原件复核"),
            ],
            doubleReady=ready,
            stats={},
            earlyStats={},
            earlyDoubleStats={},
        )

    monkeypatch.setattr(study, "build", build)
    result = study.current_reader("D")
    assert [c["kind"] for c in result["cases"]] == (
        ["五维", "五维"] if ready else []
    ) + ["原件复核"]
    if ready:
        assert result["cases"][0] == {"kind": "五维", "dim": "证据充分性"}
        assert "stage" not in result["cases"][1]
    assert not {"history", "earlyStats", "stats", "earlyDoubleStats"} & result.keys()
    chosen, missing = result["currentRuns"]
    assert missing is None
    assert chosen["id"] == "current"
    assert chosen["scores"] == [
        dict(version="confirmed", rows={"i": dict(reviews=[2])})
    ]


def test_blind_review_rejects_unbound_source(monkeypatch):
    monkeypatch.setattr(
        study,
        "read",
        lambda _: {s: {"request": {"x": "changed"}} for _, s, _ in clarify.REQUESTS},
    )
    with pytest.raises(ValueError, match="补审副本"):
        clarify.payload()
