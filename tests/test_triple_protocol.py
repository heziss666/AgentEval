import json

import httpx
import pytest

from agenteval import cli_judge, diagnostic_runs, judge, line_api


def sample(k):
    return {
        "request": dict(
            task={"prompt": "task"},
            group={"question": f"group {k}"},
            item={"id": k, "text": f"check {k}"},
            docs={"private.csv": "header\n\n" + "\n".join(map(str, range(12)))},
        )
    }


@pytest.mark.parametrize("model", ["deepseek", "qwen", "kimi"])
def test_prefix_and_experimental_citations(model, monkeypatch):
    for key in ["DEEPSEEK_JUDGE_API_KEY", "DASHSCOPE_API_KEY", "MOONSHOT_API_KEY"]:
        monkeypatch.setenv(key, "test-only")
    cfg = diagnostic_runs.config(model)
    captured = []

    def handler(req):
        msg = json.loads(req.content)["messages"]
        assert [m["role"] for m in msg] == ["system", "user"]
        captured.append(msg)
        key = json.loads(msg[1]["content"])["criterion_id"]
        refs = (
            ["0:2", "1:5", "0:27", "bad"]
            if key == "A"
            else [f"0:{i}" for i in range(3, 15)]
        )
        verdict = dict(
            criterion_id=key,
            decision="PASS",
            basis="evidence",
            reason="checked",
            refs=refs,
        )
        return httpx.Response(
            200,
            json=dict(
                choices=[
                    dict(
                        finish_reason="stop", message=dict(content=json.dumps(verdict))
                    )
                ],
                usage=dict(
                    prompt_tokens=111, prompt_tokens_details={"cached_tokens": 32}
                ),
            ),
        )

    current = dict(cfg, triple_protocol=line_api.TRIPLE_PROTOCOL)
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        a, b = [
            diagnostic_runs.request(model, current, sample(k), client) for k in "AB"
        ]
        assert a["decision"] == b["decision"] == "PASS"
        assert a["attempts"] == b["attempts"] == ["ok"]
        assert a["usage"]["cached_input_tokens"] == 32
        assert len(a["citation_issues"]) == 4 and not a["evidence"]
        assert b["citation_issues"] == {"引用超过 8 条": 1} and len(b["evidence"]) == 8
        left, right = captured
        assert left[0] == right[0]
        for msg in captured:
            assert list(json.loads(msg[1]["content"])) == [
                "question",
                "submissions",
                "group",
                "criterion",
                "criterion_id",
            ]
        assert (
            left[1]["content"].split('"group":')[0]
            == right[1]["content"].split('"group":')[0]
        )
        old = diagnostic_runs.request(model, cfg, sample("B"), client)
        assert old["decision"] == "ERROR" and len(old["attempts"]) == 2
        assert list(json.loads(captured[-1][1]["content"]))[-1] == "submissions"


@pytest.mark.parametrize(
    "changes",
    [
        {"decision": "INVALID"},
        {"criterion_id": "B"},
        {"reason": " "},
        {"basis": "omission"},
        {"basis": "uncertain"},
        {"decision": "REVIEW"},
    ],
)
def test_invalid_verdict_still_rejected(changes):
    data = dict(
        criterion_id="A", decision="PASS", basis="evidence", reason="ok", refs=[]
    )
    with pytest.raises(ValueError):
        cli_judge.decode(
            json.dumps(dict(data, **changes)), "A", {}, judge.unique, advisory_refs=True
        )


def test_warning_cannot_promote_unverified_formal_score():
    raw = json.dumps(
        dict(criterion_id="A", decision="PASS", basis="evidence", reason="ok")
    )
    row = cli_judge.decode(raw, "A", {}, judge.unique, advisory_refs=True)
    assert row["citation_issues"]
    assert judge.automatic(row, {})["decision"] == "REVIEW"
    with pytest.raises(ValueError):
        cli_judge.decode(raw, "A", {}, judge.unique)
