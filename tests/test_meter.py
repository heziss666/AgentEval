import json
import pytest
from agenteval import meter, judge_archive


def test_per_attempt_retries_without_double_charging(monkeypatch):
    config = dict(model="m", provider="p")

    def read(rid, key, docs):
        n = {"bad": 1, "valid": 2}[rid]
        return dict(attempt=n, model="m", provider="p"), json.dumps(
            {
                "usage": {
                    "prompt_tokens": 100,
                    "completion_tokens": n,
                    "prompt_tokens_details": {"cached_tokens": 28},
                }
            }
        ).encode()

    monkeypatch.setattr(judge_archive, "read", read)
    row = dict(
        usage=dict(prompt_tokens=100, completion_tokens=2),
        attempts=["ValueError", "ok"],
        response_ids=["bad", "valid"],
    )
    r = dict(
        config=config, rows={"x": row}, history={"x": [dict(attempts=["HTTP 429"])]}
    )
    seen = set()
    records = list(meter.ledger(r, {}, seen))
    summary = meter.summarize(records, [1, 10])
    assert summary["prompt"] == 200 and summary["completion"] == 3
    assert summary["cache_read"] == 56 and summary["cache_write"] is None
    assert summary["estimated_cny"] == pytest.approx(0.00023)
    assert (
        summary["retried"] == 2
        and summary["unknown"] == 1
        and summary["error_with_usage"] == 1
    )
    with pytest.raises(ValueError, match="重复"):
        list(meter.ledger(r, {}, seen))
    row["usage"]["prompt_tokens"] = 300
    with pytest.raises(ValueError, match="不一致"):
        list(meter.ledger(r, {}, set()))


def test_missing_usage_never_imputed():
    row = dict(attempts=["ConnectError", "ReadTimeout"])
    stats = meter.summarize(list(meter.attempts(row, "a", {}, {}, set())), (10, 20))
    assert stats["calls"] == stats["unknown"] == 2
    assert stats["estimated_cny"] is None and stats["cache_read"] is None
    assert (
        meter.token_fields(dict(prompt_tokens=50, cached_tokens=80))["cache_read"]
        is None
    )
    assert meter.token_fields(dict(prompt_tokens=True))["prompt"] is None


def test_legacy_last_response_only():
    v = dict(
        attempts=["IndexError", "ok"],
        usage={"prompt_tokens": 1000, "completion_tokens": 50},
    )
    a, b = list(meter.attempts(v, "x", {}, {}, set()))
    assert not a["known"] and b["known"]
    assert b["prompt"] == 1000 and a["prompt"] is None
