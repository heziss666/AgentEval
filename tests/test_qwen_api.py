import json
from threading import Event

import httpx
import pytest
from agenteval import judge, runtime, qwen_judge as q, worker
from agenteval.store import Store


@pytest.fixture
def qwen(monkeypatch):
    monkeypatch.setenv("AGENTEVAL_JUDGE_URL", q.URL)
    monkeypatch.setenv("AGENTEVAL_JUDGE_MODEL", q.MODEL)
    monkeypatch.setenv("AGENTEVAL_JUDGE_CODEX_MODEL", "never-use")
    monkeypatch.setenv("DASHSCOPE_API_KEY", "test-only")
    monkeypatch.setenv("AGENTEVAL_MAIN_FULL_TEXT", "1")


def call(handler, halt=None, docs=None):
    docs = docs or {"hidden_name.md": "text\n17"}
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        return judge.automatic(
            judge.ask(
                dict(prompt="Q", split="main"),
                dict(question="G"),
                dict(id="K", text="test"),
                docs,
                client,
                halt=halt,
            ),
            docs,
        )


def response(item="K", refs=("0:2",), decision="PASS", basis="evidence", finish="stop"):
    content = json.dumps(
        dict(
            criterion_id=item, decision=decision, reason="理由", basis=basis, refs=refs
        )
    )
    return httpx.Response(
        200,
        json=dict(
            choices=[dict(finish_reason=finish, message=dict(content=content))],
            usage=dict(total_tokens=90, other="sensitive"),
        ),
    )


def test_config(qwen, monkeypatch):
    cfg = judge.settings("auto")
    assert (
        cfg["ready"]
        and cfg["provider"] == "qwen-beijing"
        and "test-only" not in str(cfg)
    )
    assert (
        judge.text_limit(dict(split="main"), cfg) == 220000
        and judge.text_limit(dict(split="easy"), cfg) == 64000
    )
    assert "DASHSCOPE_API_KEY" not in runtime._env("codex") | runtime._env("dsh")
    monkeypatch.setenv("AGENTEVAL_JUDGE_URL", q.URL + ".invalid")
    assert not judge.config()["ready"]
    monkeypatch.setenv(
        "AGENTEVAL_JUDGE_URL",
        "https://ws-demo.cn-beijing.maas.aliyuncs.com/compatible-mode/v1",
    )
    assert judge.config()["ready"]
    monkeypatch.delenv("DASHSCOPE_API_KEY")
    assert not judge.config()["ready"]
    assert call(lambda _: pytest.fail("no key"))["decision"] == "ERROR"


def test_payload_and_evidence(qwen):
    def transport(r):
        assert str(r.url) == q.URL + "/chat/completions"
        assert r.headers["Authorization"] == "Bearer test-only"
        data = json.loads(r.content)
        assert (
            not data["enable_thinking"]
            and data["response_format"]["type"] == "json_object"
        )
        assert "hidden_name" not in str(data) and "test-only" not in str(data)
        assert json.loads(data["messages"][1]["content"])["submissions"] == {
            "file-0": "0:1|text\n0:2|17"
        }
        return response()

    value = call(transport)
    assert value["decision"] == "PASS" and value["usage"] == {"total_tokens": 90}
    assert (
        value["evidence"][0]["quote"] == "17"
        and value["evidence"][0]["file"] == "hidden_name.md"
    )
    v = call(lambda _: response(refs=(), decision="FAIL", basis="omission"))
    assert v["decision"] == "FAIL" and v["checked"] == {"hidden_name.md": 2}
    assert (
        call(lambda _: response(refs=(), decision="REVIEW", basis="uncertain"))[
            "decision"
        ]
        == "REVIEW"
    )
    assert (
        call(lambda _: pytest.fail("oversize"), docs={"file": "a" * 220001})["decision"]
        == "REVIEW"
    )


@pytest.mark.parametrize(
    "fields",
    [dict(refs=["0:3"]), dict(finish="length"), dict(item="wrong"), dict(refs=[])],
)
def test_invalid_evidence(qwen, fields):
    v = call(lambda _: response(**fields))
    assert v["decision"] == "ERROR" and len(v["attempts"]) == 2


@pytest.mark.parametrize("status", [401, 403, 429])
def test_stop(qwen, status):
    e = Event()
    v = call(lambda _: httpx.Response(status, text="test-only"), halt=e)
    assert "test-only" not in str(v) and len(v["attempts"]) == 1 and e.is_set()
    assert call(lambda _: pytest.fail("paused"), halt=e)["attempts"] == []


def test_worker_qwen(qwen, tmp_path, monkeypatch):
    db = Store(tmp_path)
    eid = db.submit("offline", ["S"], ["codex"], "test", mode="import", engine="auto")
    rid = db.runs(eid)[0]["id"]

    def transport(r):
        k = json.loads(json.loads(r.content)["messages"][1]["content"])["criterion_id"]
        return response(item=k)

    with httpx.Client(transport=httpx.MockTransport(transport)) as client:
        monkeypatch.setattr(httpx, "post", client.post)
        db.ingest(rid, {"sample.md": "text\n17"})
        worker.step(db)
    sheet = db.sheet(rid)
    assert sheet["summary"]["done"] == 28
    assert json.loads(sheet["config"])[
        "version"
    ] == q.VERSION and "test-only" not in str(sheet)
