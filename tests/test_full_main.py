"""Main opt-in changes only the input budget. Evidence and CLI prompts stay identical."""

import json

from agenteval import judge, supplement, cli_judge
from agenteval.store import score_stamp


def test_full_cli_scope_and_fingerprint(monkeypatch):
    monkeypatch.delenv("AGENTEVAL_JUDGE_URL", raising=False)
    monkeypatch.setenv("AGENTEVAL_JUDGE_CODEX_MODEL", "stub")
    monkeypatch.setattr("agenteval.runtime._prefix", lambda _: ["stub"])
    monkeypatch.delenv("AGENTEVAL_MAIN_FULL_TEXT", raising=False)
    old = judge.settings("auto")
    monkeypatch.setenv("AGENTEVAL_MAIN_FULL_TEXT", "1")
    full = judge.settings("auto")
    assert dict(old, main_full_text_limit=220000) == full
    assert judge.text_limit({"split": "easy"}, full) == 64000
    assert judge.text_limit({"split": "main"}, old) == 64000
    assert judge.text_limit({"split": "main"}, dict(full, endpoint="http")) == 64000
    r = dict(mode="live", snapshot=json.dumps(dict(rubric_hash="sample")))
    assert score_stamp(r, old) != score_stamp(r, full)
    t = dict(prompt="test", split="main")
    group = dict(question="description")
    item = dict(id="F.08.02", text="item")
    docs = {"one.csv": "a" * 60000, "two.html": "b" * 110000 + "\nlast line"}

    def check(model, payload):
        files = payload["submissions"]
        assert files["file-1"].endswith("2|last line")
        assert len(files["file-0"]) == 60002
        return json.dumps(
            dict(
                criterion_id=item["id"],
                decision="PASS",
                reason="full",
                refs=["1:2"],
                basis="evidence",
            )
        ), {}

    monkeypatch.setattr(cli_judge, "infer", check)
    verdict = judge.automatic(judge.ask(t, group, item, docs), docs)
    assert (
        verdict["decision"] == "PASS" and verdict["evidence"][0]["quote"] == "last line"
    )
    assert (
        judge.ask(t, group, item, dict(docs, extra="c" * 60000))["decision"] == "REVIEW"
    )


def test_static_catalog_definition_list():
    assert supplement.extract(
        "doc.html",
        b'<nav><a href="#x">Title</a></nav><dl><dt>event</dt><dd>payload</dd></dl>',
    ).splitlines() == ["Title", "event", "payload"]
