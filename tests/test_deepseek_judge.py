"""DeepSeek must use the same evidence checks, without sharing credentials with the Agent."""

import json
import httpx
import pytest
from agenteval import (
    deepseek_judge as ds,
    judge,
    runtime,
    full_results as report,
    diagnostics as d,
    full_pairs as f,
)
from scripts import judge_deepseek as job


def test_deepseek_config_and_transport(monkeypatch):
    monkeypatch.setenv("AGENTEVAL_JUDGE_URL", ds.URL)
    monkeypatch.setenv("AGENTEVAL_JUDGE_MODEL", ds.MODEL)
    monkeypatch.setenv("AGENTEVAL_MAIN_FULL_TEXT", "1")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "agent-only")
    assert not judge.config()["ready"]
    monkeypatch.setenv("DEEPSEEK_JUDGE_API_KEY", "judge-only")
    cfg = judge.settings("auto")
    assert cfg["ready"] and cfg["provider"] == "deepseek"
    assert judge.text_limit(dict(split="main"), cfg) == 220000
    assert "judge-only" not in str(cfg)
    assert "DEEPSEEK_JUDGE_API_KEY" not in runtime._env("codex") | runtime._env("dsh")
    docs = {"actual_name.md": "a\n17"}
    calls = []

    def handle(req):
        assert str(req.url) == ds.URL + "/chat/completions"
        assert req.headers["authorization"] == "Bearer judge-only"
        body = json.loads(req.content)
        assert body["model"] == ds.MODEL and body["thinking"] == {"type": "enabled"}
        assert body["reasoning_effort"] == "high" and body["response_format"] == {
            "type": "json_object"
        }
        assert "actual_name" not in str(body)
        payload = json.loads(body["messages"][1]["content"])
        assert payload["submissions"] == {"file-0": "0:1|a\n0:2|17"}
        calls.append(payload)
        ref = "0:3" if len(calls) == 1 else "0:2"
        raw = json.dumps(
            dict(
                criterion_id="A",
                decision="PASS",
                basis="evidence",
                refs=[ref],
                reason="匹配",
            )
        )
        return httpx.Response(
            200,
            json=dict(
                model=ds.MODEL,
                choices=[
                    dict(
                        finish_reason="stop",
                        message=dict(content=raw, reasoning_content="never-store"),
                    )
                ],
            ),
        )

    with httpx.Client(transport=httpx.MockTransport(handle)) as c:
        v = judge.automatic(
            judge.ask(
                dict(prompt="q"), dict(question="g"), dict(id="A", text="17"), docs, c
            ),
            docs,
        )
        assert v["decision"] == "PASS" and v["evidence"][0]["quote"] == "17"
        assert "never-store" not in str(v) and calls[0] == calls[1]
        for url, model in [(ds.URL + ".invalid", ds.MODEL), (ds.URL, "wrong-model")]:
            monkeypatch.setenv("AGENTEVAL_JUDGE_URL", url)
            monkeypatch.setenv("AGENTEVAL_JUDGE_MODEL", model)
            assert not judge.config()["ready"]
            assert judge.ask({}, {}, {}, {}, c)["decision"] == "ERROR"
    assert len(calls) == 2


def test_frozen_deepseek_60(monkeypatch, tmp_path):
    if not f.PACK.exists():
        pytest.skip("local archives required")
    monkeypatch.setenv("DEEPSEEK_JUDGE_API_KEY", "test-key")
    for group in job.PATHS:
        monkeypatch.setitem(job.PATHS, group, tmp_path / (group + ".json"))

    def fake(model, cfg, s, client):
        from scripts.judge_ab import digest

        system, user = job.messages(s)
        return dict(
            decision="REVIEW",
            elapsed_s=0,
            attempts=["ok"],
            response_model=ds.MODEL,
            request_hashes=[dict(system=digest(system), user=digest(user))],
        )

    monkeypatch.setattr(job.runs, "request", fake)
    job.run()
    original = report.deepseek_fragments()
    assert len(original["rows"]) == 30 and original["state"] == "finished"

    def fail(*args):
        raise AssertionError("duplicate billing")

    monkeypatch.setattr(job.runs, "request", fail)
    job.run()
    assert d.load(job.PATHS["fragments"]) == original
    original["rows"]["H01"]["request_hashes"][0]["user"] = "invalid"
    d.save(job.PATHS["fragments"], original, required=True)
    with pytest.raises(ValueError):
        report.deepseek_fragments()
