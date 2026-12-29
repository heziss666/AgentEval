from pathlib import Path
import pytest
import json
import httpx
from streamlit.testing.v1 import AppTest
from agenteval.store import Store
from agenteval import judge, benchmark, worker, runtime, history


def test_structured_tool_and_sandbox():
    events = []
    r = runtime._Run("codex", Path.cwd(), events.append)
    for item in [
        {
            "type": "command_execution",
            "aggregated_output": "orchestrator_helper_exit_nonzero",
            "id": "one",
            "exit_code": 1,
        },
        {
            "type": "agent_message",
            "text": "Blocked by sandbox startup failure. No files were read or written.",
        },
    ]:
        r.accept(json.dumps({"type": "item.completed", "item": item}))
    assert r.failed and "沙箱" in r.diagnosis
    projected = history._codex(
        {
            "type": "response_item",
            "payload": {
                "type": "custom_tool_call_output",
                "call_id": "foo",
                "output": [{"type": "input_text", "text": "answer 90"}],
            },
        }
    )
    assert "answer 90" in projected["summary"]


def test_judge_round_trip_and_fail_closed(monkeypatch):
    for k, v in {"URL": "http://localhost:1234/v1", "MODEL": "local"}.items():
        monkeypatch.setenv("AGENTEVAL_JUDGE_" + k, v)
    t = benchmark.catalog()["B"]
    g = t["groups"][0]

    def api(request):
        msg = request.read().decode()
        assert "secret-name" not in msg and "Trace" not in msg
        outcome = dict(
            criterion_id="B.01.01",
            decision="PASS",
            reason="OK",
            evidence=[dict(file="file-0", line_start=1, line_end=1, quote="balance")],
        )
        return httpx.Response(
            200, json=dict(choices=[dict(message=dict(content=json.dumps(outcome)))])
        )

    with httpx.Client(transport=httpx.MockTransport(api)) as client:
        v = judge.ask(t, g, g["items"][0], {"secret-name.md": "balance"}, client)
        assert v["evidence"][0]["file"] == "secret-name.md"
        assert v["decision"] == "REVIEW" and v["suggestion"] == "PASS"
        bad = judge.ask(t, g, g["items"][0], {"secret-name.md": "wrong"}, client)
        assert bad["decision"] == "ERROR" and len(bad["attempts"]) == 2


def test_screen_rejects_bad_pass():
    from agenteval.calibration import screen

    labels = [
        {
            "id": str(i),
            "label": "FAIL" if i % 2 else "PASS",
            "critical": i == 1,
            "category": ["numeric", "matching", "semantic"][i // 8],
        }
        for i in range(24)
    ]
    a = [x["label"] for x in labels]
    assert screen(labels, a, a)["passed"]
    b = a.copy()
    b[1] = "PASS"
    assert not screen(labels, b, a)["passed"]
    with pytest.raises(ValueError):
        screen(labels[:10], a, a)


def test_each_page_and_review(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTEVAL_HOME", str(tmp_path))
    db = Store(tmp_path)
    eid = db.submit("run", ["B", "G"], ["codex", "dsh"], token="a", mode="demo")
    while worker.step(db):
        pass
    app = AppTest.from_file("app.py", default_timeout=45).run()
    assert not app.exception
    for j in (1, 2, 3, 4, 5):
        app.button(key="nav" + str(j)).click().run()
        assert not app.exception
    assert len(app.tabs) == 3
    app.radio[0].set_value("REVIEW")
    next(t for t in app.text_area if t.label == "判定理由").set_value("reason")
    next(t for t in app.text_input if "原文" in t.label).set_value("location")
    next(b for b in app.button if "提交复核" in b.label).click().run()
    assert not app.exception
    assert db.many("select * from review")
    app.button(key="nav6").click().run()
    assert not app.exception
    assert db.runs(eid)[0]["state"] == "succeeded"
