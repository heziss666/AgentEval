import json

import httpx
import pytest

from agenteval import diagnostic_runs as api, judge_archive, line_api
from scripts.report_judge_ab import messages

DOCS = {"response.txt": "line 1"}
SAMPLE = dict(
    request=dict(
        task=dict(prompt="task"),
        group=dict(question="group"),
        item=dict(id="A", text="check"),
        docs=DOCS,
    )
)


def call(monkeypatch, handler):
    monkeypatch.setenv("DASHSCOPE_API_KEY", "test-only")
    with httpx.Client(transport=httpx.MockTransport(handler)) as c:
        return api.request("qwen", api.config("qwen"), SAMPLE, c)


def test_strict_rejection_keeps_both_responses_and_can_replay(monkeypatch):
    raw = json.dumps(
        dict(
            criterion_id="A",
            decision="PASS",
            basis="evidence",
            reason="checked",
            refs=["0:999"],
        )
    )
    body = json.dumps(
        dict(choices=[dict(finish_reason="stop", message=dict(content=raw))])
    ).encode()
    val = call(monkeypatch, lambda r: httpx.Response(200, content=body))
    assert val["decision"] == "ERROR"
    ids = val["response_ids"]
    assert len(set(ids)) == 2
    for number, ident in enumerate(ids, 1):
        meta, stored = judge_archive.read(ident, "A", DOCS)
        assert stored == body and meta["attempt"] == number
        assert meta["request_sha256"] and "test-only" not in json.dumps(meta)
        with pytest.raises(IndexError, match="line index"):
            line_api.replay(ident, "A", DOCS)
        opinion = line_api.replay(ident, "A", DOCS, advisory_refs=True)
        assert opinion["suggestion"] == "PASS" and opinion["citation_issues"]
        assert opinion["decision"] == "REVIEW"
        with pytest.raises(ValueError):
            line_api.replay(ident, "A", {"response.txt": "changed"})
        with pytest.raises(ValueError):
            line_api.replay(ident, "B", DOCS)
        file = judge_archive.root() / (ident + ".json")
        file.write_text(json.dumps(dict(meta, body="replaced")), encoding="utf8")
        with pytest.raises(ValueError):
            judge_archive.read(ident, "A", DOCS)


def test_archive_non_utf8_status_and_secret(monkeypatch):
    def handler(req):
        return httpx.Response(403, content=b"\xffBearer test-only")

    val = call(monkeypatch, handler)
    assert val["attempts"] == ["HTTP 403"]
    (ident,) = val["response_ids"]
    meta, stored = judge_archive.read(ident, "A", DOCS)
    assert meta["redacted"] and stored == b"\xffBearer [redacted]"
    with pytest.raises(ValueError):
        line_api.replay(ident, "A", DOCS)


def test_archive_failure_does_not_repeat_api(monkeypatch):
    hits = []

    def handler(req):
        hits.append(req)
        return httpx.Response(200, content=b"bad json")

    def fail(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(judge_archive, "capture", fail)
    with pytest.raises(OSError):
        call(monkeypatch, handler)
    assert len(hits) == 1


def test_dry_prompt_has_no_archive():
    assert len(messages(SAMPLE)) == 2
    assert not judge_archive.root().exists()
