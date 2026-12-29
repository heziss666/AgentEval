import pytest
from scripts import screen_main as screen, start_qwen
from agenteval import judge, benchmark, qwen_judge


def test_original_shortlist_in_catalog():
    rows = screen.shortlist()
    assert len(rows) == 65 and len({r["task_id"] for r in rows}) == 65
    picks = sorted((r for r in rows if r["priority"]), key=lambda r: r["priority"])
    assert len(picks) == len({r["task_id"].split("__")[0] for r in picks}) == 3
    assert [(r["groups"], r["conditions"], r["weight"]) for r in picks] == [
        (7, 25, 50),
        (10, 37, 82),
        (11, 44, 96),
    ]
    tasks = benchmark.catalog()
    assert len(tasks) == 17
    assert {tasks[k]["task_id"] for k in "CHP"} == {r["task_id"] for r in picks}


def test_local_hash_and_bounds(monkeypatch, tmp_path):
    monkeypatch.setattr(screen, "ROOT", tmp_path)
    (tmp_path / "x").write_bytes(b"changed")
    for p in ("x", "../x", "missing"):
        with pytest.raises(ValueError):
            screen.getfile(p, "https://example.invalid", "bad", False)


def test_masked_prompt(monkeypatch):
    monkeypatch.setattr(start_qwen, "config", lambda: None)
    monkeypatch.setattr(start_qwen.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(start_qwen.getpass, "getpass", lambda _: "temporary")
    for key in (
        "DASHSCOPE_API_KEY",
        "AGENTEVAL_JUDGE_URL",
        "AGENTEVAL_JUDGE_MODEL",
        "AGENTEVAL_MAIN_FULL_TEXT",
    ):
        monkeypatch.setenv(key, "")
        monkeypatch.delenv(key)
    start_qwen.configure()
    assert judge.config()["ready"] and judge.config()["endpoint"] == qwen_judge.URL
    assert "temporary" not in str(judge.settings("auto"))


def test_no_key_leak_to_other_urls(monkeypatch):
    monkeypatch.setattr(start_qwen, "config", lambda: None)
    monkeypatch.setenv("AGENTEVAL_JUDGE_URL", "https://example.invalid")
    monkeypatch.setattr(
        start_qwen.getpass, "getpass", lambda _: pytest.fail("wrong host")
    )
    with pytest.raises(SystemExit):
        start_qwen.configure()
