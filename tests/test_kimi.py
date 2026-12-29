import json
import httpx
import pytest

from agenteval import judge, runtime
from agenteval.store import Store
from threading import Event


@pytest.fixture
def moon(monkeypatch):
    monkeypatch.setenv("MOONSHOT_API_KEY", "moon-test-secret")
    monkeypatch.setenv("AGENTEVAL_JUDGE_URL", "https://api.moonshot.cn/v1")
    monkeypatch.setenv("AGENTEVAL_JUDGE_MODEL", "kimi-k3.1-pro")
    monkeypatch.setenv("AGENTEVAL_MAIN_FULL_TEXT", "1")
    monkeypatch.setenv("AGENTEVAL_JUDGE_CODEX_MODEL", "gpt-6.1-terra")
    monkeypatch.setenv("DASHSCOPE_API_KEY", "unrelated")


def ask(handler, halt=None):
    docs = {"named-file.csv": "header\n17"}
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        v = judge.ask(
            dict(prompt="question", split="main"),
            dict(question="group"),
            dict(id="A", text="17"),
            docs,
            client,
            halt=halt,
        )
        return judge.automatic(v, docs)


def test_moonshot(moon, tmp_path):
    cfg = judge.settings("auto")
    assert (
        cfg["ready"]
        and cfg["provider"] == "moonshot-cn"
        and cfg["reasoning_effort"] == "high"
    )
    assert "moon-test-secret" not in str(cfg)
    assert judge.text_limit({"split": "main"}, cfg) == 220000
    assert judge.text_limit({"split": "easy"}, cfg) == 64000
    assert "MOONSHOT_API_KEY" not in runtime._env("codex") | runtime._env("dsh")
    db = Store(tmp_path)
    eid = db.submit("case", ["B"], ["codex"], "one", engine="auto")
    assert json.loads(db.exp(eid)["config"])["judge"] == cfg

    def reply(req):
        assert str(req.url) == "https://api.moonshot.cn/v1/chat/completions"
        assert req.headers["authorization"] == "Bearer moon-test-secret"
        d = json.loads(req.content)
        assert d["model"] == cfg["model"] and d["reasoning_effort"] == "high"
        assert d["response_format"] == {"type": "json_object"}
        assert "enable_thinking" not in d and "temperature" not in d
        assert "named-file" not in str(d) and "0:2|17" in str(d)
        raw = json.dumps(
            dict(
                criterion_id="A",
                decision="PASS",
                basis="evidence",
                refs=["0:2"],
                reason="匹配",
            )
        )
        return httpx.Response(
            200,
            json={
                "model": d["model"],
                "choices": [
                    dict(
                        finish_reason="stop",
                        message={"content": raw, "reasoning_content": "private"},
                    )
                ],
                "usage": {"total_tokens": 71},
            },
        )

    value = ask(reply)
    assert value["decision"] == "PASS" and value["evidence"][0]["quote"] == "17"
    assert value["response_model"] == cfg["model"] and value["usage"] == {
        "total_tokens": 71
    }
    assert "private" not in str(value)


def test_moonshot_protects_key_and_never_falls_back(moon, monkeypatch):
    for url, model in [
        ("https://api.moonshot.cn.attacker.invalid/v1", "kimi-k3.1-pro"),
        ("https://api.moonshot.cn/v1", "qwen-plus"),
        ("https://example.invalid/v1", "openai/gpt-5"),
        ("", ""),
    ]:
        monkeypatch.setenv("AGENTEVAL_JUDGE_URL", url)
        monkeypatch.setenv("AGENTEVAL_JUDGE_MODEL", model)
        monkeypatch.setenv("AGENTEVAL_JUDGE_KEY", "other")
        assert not judge.config()["ready"]
        assert ask(lambda r: pytest.fail("must not send"))["decision"] == "ERROR"


def test_wrong_model_cannot_score(moon):
    def respond(req):
        raw = json.dumps(
            dict(
                criterion_id="A",
                decision="PASS",
                basis="evidence",
                refs=["0:2"],
                reason="匹配",
            )
        )
        return httpx.Response(
            200,
            json=dict(
                model="gpt-example",
                choices=[dict(finish_reason="stop", message=dict(content=raw))],
            ),
        )

    assert ask(respond)["decision"] == "ERROR"


def test_unauthorized_stops_batch(moon):
    halt = Event()
    v = ask(lambda r: httpx.Response(401, text="moon-test-secret"), halt)
    assert (
        v["decision"] == "ERROR" and halt.is_set() and "moon-test-secret" not in str(v)
    )


def test_launcher_uses_kimi_over_local_qwen(monkeypatch):
    from scripts import start_kimi

    monkeypatch.setattr(start_kimi, "config", lambda: None)
    monkeypatch.setenv("AGENTEVAL_JUDGE_MODEL", "qwen-plus")
    monkeypatch.setenv(
        "AGENTEVAL_JUDGE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1"
    )
    monkeypatch.setattr(start_kimi.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(start_kimi.getpass, "getpass", lambda _: "test-one-session")
    start_kimi.configure()
    cfg = judge.config()
    assert cfg["provider"] == "moonshot-cn" and cfg["ready"]
    assert "test-one-session" not in str(cfg)
