from agenteval import runtime


def test_live_codex_and_legacy_retry_use_terra_high(tmp_path, monkeypatch):
    from agenteval.store import Store

    db = Store(tmp_path)
    eid = db.submit("new", ["B"], ["codex", "dsh"], "new")
    codex, dsh = db.runs(eid)
    assert codex["model"] == "gpt-6.1-terra" and not dsh["model"]
    db.cancel(codex["id"])
    # Older runs saved the implicit CLI selection as an empty string.
    with db.tx() as conn:
        conn.execute("update run set model='' where id=?", (codex["id"],))
    retry = db.run(db.retry(codex["id"]))
    assert retry["model"] == "gpt-6.1-terra"
    assert db.run(codex["id"])["model"] == ""
    calls = []

    def capture(argv, cwd, env, stdin, timeout, cancelled, accept):
        calls.append(argv)
        accept('{"type":"turn.completed"}')
        return 0, ""

    monkeypatch.setattr(runtime, "_prefix", lambda a: ["codex"])
    monkeypatch.setattr(runtime._process, "run", capture)
    for model in [retry["model"], "other"]:
        runtime.execute("codex", tmp_path, "test", 8, lambda: False, lambda e: None, model)
    args = calls[0]
    assert args[args.index("--model") + 1] == "gpt-6.1-terra"
    assert args[args.index('model_reasoning_effort="high"') - 1] == "-c"
    assert not any("model_reasoning_effort" in arg for arg in calls[1])


def test_mxc_per_process_only(monkeypatch, tmp_path):
    monkeypatch.setenv("AGENTEVAL_CODEX_MXC", "1")
    seen = []

    def cli(argv, cwd, env, stdin, timeout, cancelled, accept):
        seen.extend(argv)
        accept('{"type":"turn.completed"}')
        return 0, ""

    monkeypatch.setattr(runtime, "_prefix", lambda a: ["codex"])
    monkeypatch.setattr(runtime._process, "run", cli)
    result = runtime.execute(
        "codex", tmp_path, "test", 8, lambda: False, lambda e: None
    )
    assert result["state"] == "succeeded"
    assert "windows.sandbox=mxc" in seen and "workspace-write" in seen
