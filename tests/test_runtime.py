"""Offline subprocess tests. The executable boundary is a small local Python CLI."""

import os
import subprocess
import sys
import time

import psutil
import pytest

from agenteval import runtime


def install_cli(monkeypatch, tmp_path, body):
    script = tmp_path / "fake cli.py"
    script.write_text(
        "import os, sys, json, time, pathlib, subprocess\n" + body, encoding="utf-8"
    )
    monkeypatch.setattr(
        runtime, "_prefix", lambda agent: [sys.executable, "-I", "-u", str(script)]
    )


def play(monkeypatch, tmp_path, rows, *, agent="dsh", code=0, emit=None):
    install_cli(
        monkeypatch,
        tmp_path,
        f"for row in {rows!r}: print(json.dumps(row))\nsys.exit({code})",
    )
    return runtime.execute(
        agent, tmp_path, "prompt", 10, lambda: False, emit or (lambda e: None)
    )


def test_discover_checks_help_without_exposing_stderr(tmp_path, monkeypatch):
    install_cli(
        monkeypatch,
        tmp_path,
        """
if sys.argv[1:] == ['--version']:
    print("0.2.1-rc.2")
elif sys.argv[1:] == ['--profile', 'headless', '--help']:
    print('--json')
else:
    sys.exit(1)
print('private',file=sys.stderr)
""",
    )
    found = runtime.discover("dsh")
    assert found["available"] and found["version"] == "0.2.1-rc.2"
    assert "private" not in str(found)


def test_config_does_not_accept_shell(monkeypatch):
    monkeypatch.setenv("AGENTEVAL_DSH_JS", "foo.js & more")
    assert not runtime.discover("dsh")["available"]
    assert not runtime.discover("powershell")["available"]


def test_codex_uses_stdin_isolated_final_and_restricted_environment(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("AGENTEVAL_JUDGE_KEY", "not-for-agent")
    install_cli(
        monkeypatch,
        tmp_path,
        r"""
args=sys.argv[1:]
assert args[0]=='exec' and args[-1]=='-' and '--json' in args
assert args[args.index('--sandbox')+1]=='workspace-write'
assert args[args.index('--model')+1]=='example'
assert 'AGENTEVAL_JUDGE_KEY' not in os.environ
assert pathlib.Path.cwd().name.startswith('test_codex')
assert sys.stdin.buffer.read().decode()=='测试 & echo /?'
dest=pathlib.Path(args[args.index('--output-last-message')+1])
assert not dest.is_relative_to(pathlib.Path.cwd())
dest.write_text('完整交付',encoding='utf-8')
print('x'*500000,file=sys.stderr)
print(json.dumps({'type':'thread.started','thread_id':'abc'}))
print(json.dumps({'type':'item.completed','item':{'type':'reasoning','text':'private'}}))
print(json.dumps({'type':'item.completed','item':{'type':'agent_message','text':'draft'}}))
print(json.dumps({'type':'item.completed','item':{'id':'t','type':'command_execution',
    'command':'type ledger.csv','aggregated_output':'1621.50','exit_code':0}}))
print(json.dumps({'type':'turn.completed','usage':{'input_tokens':5,'output_tokens':2,'other':'private'}}))
""",
    )
    events = []
    out = runtime.execute(
        "codex", tmp_path, "测试 & echo /?", 10, lambda: False, events.append, "example"
    )
    assert (out["state"], out["final"], out["session_id"]) == (
        "succeeded",
        "完整交付",
        "abc",
    )
    assert out["trace_status"] == "ready"
    assert out["usage"]["input_tokens"] == 5
    assert "private" not in str([out, events]) and "1621.50" in str(events)


COMPLETED = {"type": "status", "phase": "turn_end", "reason": {"kind": "completed"}}
FINAL = {"type": "final", "text": "done"}


def test_dsh_projection_usage_and_privacy(tmp_path, monkeypatch):
    rows = [
        {"type": "session", "sessionId": "session-1", "cwd": str(tmp_path)},
        {"type": "thinking", "text": "private"},
        {"type": "text", "text": "private"},
        {
            "type": "tool_call",
            "callId": "cid",
            "tool": "pwsh",
            "input": {"command": "type file.csv", "reasoning": "private"},
        },
        {
            "type": "tool_result",
            "callId": "cid",
            "status": "completed",
            "result": "Authorization: Bearer private\n" + "x" * 8192,
        },
        {
            "type": "status",
            "phase": "step_end",
            "usage": {"inputTokens": 7, "outputTokens": 2},
        },
        {
            "type": "status",
            "phase": "step_end",
            "usage": {"inputTokens": 9, "outputTokens": 3},
        },
        COMPLETED,
        FINAL,
    ]
    events = []
    out = play(monkeypatch, tmp_path, rows, emit=events.append)
    assert out["state"] == "succeeded" and out["final"] == "done"
    assert out["usage"]["input_tokens"] == 16 and out["usage"]["output_tokens"] == 5
    assert all(set(e) == {"call_id", "summary", "kind", "truncated"} for e in events)
    calls = [e for e in events if e["call_id"] == "cid"]
    assert (
        len(calls) == 2 and "file.csv" in calls[0]["summary"] and calls[1]["truncated"]
    )
    assert "private" not in str([out, events])


@pytest.mark.parametrize(
    ("rows", "code", "state"),
    [
        ([COMPLETED, FINAL, {"type": "error", "message": "private"}], 0, "failed"),
        ([COMPLETED, FINAL], 1, "failed"),
        (
            [
                {"type": "status", "phase": "turn_end", "reason": {"kind": "error"}},
                FINAL,
            ],
            0,
            "failed",
        ),
        (
            [{"type": "status", "phase": "turn_end", "reason": {"kind": "new"}}, FINAL],
            0,
            "interrupted",
        ),
        ([FINAL], 0, "interrupted"),
        (
            [COMPLETED, {"type": "status", "phase": "turn_start"}, FINAL],
            0,
            "interrupted",
        ),
    ],
)
def test_final_is_not_success(tmp_path, monkeypatch, rows, code, state):
    events = []
    result = play(monkeypatch, tmp_path, rows, code=code, emit=events.append)
    assert result["state"] == state and result["error"]
    assert "private" not in str([result, events])


@pytest.mark.parametrize(
    ("code", "label"),
    [("MISSING_CREDENTIAL", "凭据"), ("RATE_LIMIT", "限流"), ("NETWORK_ERROR", "网络")],
)
def test_dsh_fixed_error_diagnosis(tmp_path, monkeypatch, code, label):
    reason = {"kind": "error", "error": {"code": code, "message": "private"}}
    rows = [{"type": "status", "phase": "turn_end", "reason": reason}, FINAL]
    out = play(monkeypatch, tmp_path, rows, code=1)
    assert label in out["error"] and "private" not in str(out)


def test_codex_auth_error_never_exposes_details(tmp_path, monkeypatch):
    rows = [{"type": "turn.failed", "error": {"message": "401 Unauthorized: private"}}]
    out = play(monkeypatch, tmp_path, rows, code=1, agent="codex")
    assert "凭据" in out["error"] and "private" not in str(out)


def test_slow_sink_still_receives_terminal_after_child_exits(tmp_path, monkeypatch):
    rows = [{"type": "tool_result", "callId": "x", "result": "line"}] * 20 + [
        COMPLETED,
        FINAL,
    ]
    result = play(monkeypatch, tmp_path, rows, emit=lambda _: time.sleep(0.02))
    assert result["state"] == "succeeded" and result["final"] == "done"


def test_rejected_and_unknown_model_options(tmp_path, monkeypatch):
    install_cli(monkeypatch, tmp_path, "pathlib.Path('started').touch()")
    for agent, model in [("dsh", "model"), ("codex", "--invalid")]:
        result = runtime.execute(
            agent, tmp_path, "hi", 10, lambda: False, lambda e: None, model
        )
        assert result["state"] == "failed" and not (tmp_path / "started").exists()


def test_missing_session_and_malformed_trace_do_not_invalidate_delivery(
    tmp_path, monkeypatch
):
    install_cli(
        monkeypatch,
        tmp_path,
        """
print('broken')
print(json.dumps({'type':'item.completed','item':{'type':'agent_message','text':'delivery'}}))
print(json.dumps({'type':'turn.completed'}))
""",
    )
    result = runtime.execute("codex", tmp_path, "hi", 10, lambda: False, lambda e: None)
    assert result["state"] == "succeeded" and result["final"] == "delivery"
    assert result["trace_status"] == "partial" and result["session_id"] == ""


def test_session_mismatch_does_not_change_answer(tmp_path, monkeypatch):
    wrong = {"type": "session", "sessionId": "other", "cwd": str(tmp_path.parent)}
    result = play(monkeypatch, tmp_path, [wrong, COMPLETED, FINAL])
    assert result["state"] == "succeeded" and not result["session_id"]
    assert result["trace_status"] == "ambiguous"
    result = play(
        monkeypatch,
        tmp_path,
        [
            {"type": "thread.started", "thread_id": "one"},
            {"type": "thread.started", "thread_id": "two"},
            {"type": "turn.completed"},
        ],
        agent="codex",
    )
    assert result["trace_status"] == "ambiguous" and not result["session_id"]


@pytest.mark.parametrize("cancel", [True, False])
def test_stop_terminates_only_its_tree(tmp_path, monkeypatch, cancel):
    marker = tmp_path / "pid"
    install_cli(
        monkeypatch,
        tmp_path,
        """
child = subprocess.Popen([sys.executable, "-I", "-c", "import time; time.sleep(20)"])
pathlib.Path("pid").write_text(str(child.pid))
time.sleep(20)
""",
    )
    other = subprocess.Popen(
        [sys.executable, "-I", "-c", "import time; time.sleep(20)"]
    )
    try:
        start = time.monotonic()
        out = runtime.execute(
            "codex",
            tmp_path,
            "hi",
            2,
            lambda: cancel and marker.exists(),
            lambda e: None,
        )
        assert out["state"] == ("cancelled" if cancel else "timed_out")
        assert time.monotonic() - start < 6 and other.poll() is None
        pid = int(marker.read_text())
        if psutil.pid_exists(pid):
            try:
                psutil.Process(pid).wait(2)
            except psutil.NoSuchProcess:
                pass
    finally:
        other.kill()
        other.wait()


@pytest.mark.skipif(os.name != "nt", reason="Windows Job Object")
def test_uncontrolled_process_never_resumes(tmp_path, monkeypatch):
    import win32job

    def deny(*args):
        raise OSError("private")

    monkeypatch.setattr(win32job, "AssignProcessToJobObject", deny)
    install_cli(monkeypatch, tmp_path, 'pathlib.Path("launched").touch()')
    out = runtime.execute("codex", tmp_path, "hi", 2, lambda: False, lambda e: None)
    assert out["state"] != "succeeded" and "private" not in out["error"]
    assert not (tmp_path / "launched").exists()


def test_codex_sandbox_environment(monkeypatch):
    from agenteval.runtime import _env

    monkeypatch.setenv("CODEX_WINDOWS_SANDBOX_PACKAGE_FAMILY", "sandbox")
    monkeypatch.setenv("AGENTEVAL_JUDGE_KEY", "private")
    assert _env("codex").get("CODEX_WINDOWS_SANDBOX_PACKAGE_FAMILY") == "sandbox"
    assert "AGENTEVAL_JUDGE_KEY" not in _env("codex")
