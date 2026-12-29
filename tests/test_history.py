import json

import pytest
import zstandard

from agenteval import history


@pytest.fixture
def logs(tmp_path, monkeypatch):
    for agent in ("codex", "dsh"):
        monkeypatch.setenv(
            "AGENTEVAL_" + agent.upper() + "_HISTORY", str(tmp_path / agent)
        )
    return tmp_path


def write(path, rows, compress=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [(json.dumps(row) + "\n").encode() for row in rows]
    if compress:
        lines = [zstandard.ZstdCompressor().compress(line) for line in lines]
    path.write_bytes(b"".join(lines))
    return path


def codex_rows(cwd, sid="aa"):
    return [
        {
            "type": "session_meta",
            "payload": {"id": sid, "cwd": str(cwd), "base_instructions": "hidden"},
        },
        {
            "type": "response_item",
            "payload": {"type": "reasoning", "summary": "hidden"},
        },
        {
            "type": "response_item",
            "payload": {
                "type": "function_call",
                "name": "exec_command",
                "arguments": '{"cmd":"type file.csv","why":"hidden"}',
                "call_id": "call_1",
            },
        },
        {
            "type": "response_item",
            "payload": {
                "type": "function_call_output",
                "output": "1621.50",
                "call_id": "call_1",
            },
        },
    ]


def dsh_rows(cwd):
    return [
        {"type": "session", "id": "session-aa", "cwd": str(cwd), "version": 4},
        {"type": "system/message", "data": {"text": "hidden"}},
        {
            "type": "tool/call",
            "data": {"name": "read", "arguments": '{"path":"file.csv"}', "callId": "x"},
        },
        {
            "type": "tool/result",
            "data": {
                "message": {
                    "role": "tool",
                    "toolCallId": "x",
                    "content": [
                        {"type": "text", "text": "1621.50"},
                        {"type": "reasoning", "text": "hidden"},
                    ],
                }
            },
        },
        {
            "type": "tool/result",
            "data": {
                "message": {
                    "role": "tool",
                    "toolCallId": "x",
                    "content": [{"type": "text", "text": "api_key=hidden"}],
                    "isError": True,
                }
            },
        },
    ]


def test_codex_read_and_association(logs):
    path = write(logs / "codex/2026/01/22/rollout-2026-aa.jsonl", codex_rows(logs))
    assert history.find_history("codex", "aa", logs) == path
    events = history.read_history("codex", path, "aa", logs)
    assert [e["kind"] for e in events] == ["tool_call", "tool_result"]
    assert [e["call_id"] for e in events] == ["call_1", "call_1"]
    assert "file.csv" in str(events) and "1621.50" in str(events)
    assert "hidden" not in str(events)


def test_dsh_multiframe_stream(logs):
    path = write(
        logs / "dsh/workspace/session-aa/session.v4.jsonl.zstd", dsh_rows(logs), True
    )
    assert history.find_history("dsh", "session-aa", logs) == path
    events = history.read_history("dsh", path, "session-aa", logs)
    assert [e["kind"] for e in events] == ["tool_call", "tool_result", "tool_error"]
    assert "file.csv" in str(events) and "1621.50" in str(events)
    assert "hidden" not in str(events)
    path.write_bytes(path.read_bytes()[:-1])
    with pytest.raises(ValueError, match="partial"):
        history.read_history("dsh", path, "session-aa", logs)


def test_dsh_reject_version_and_size(logs, monkeypatch):
    rows = dsh_rows(logs)
    path = write(logs / "dsh/session.v4.jsonl", rows)
    monkeypatch.setattr(history, "MAX_BYTES", 200)
    with pytest.raises(ValueError, match="partial"):
        history.read_history("dsh", path, "session-aa", logs)
    rows[0]["version"] = 3
    write(path, rows)
    with pytest.raises(ValueError, match="unsupported"):
        history.read_history("dsh", path, "session-aa", logs)


def test_no_fuzzy_match_or_outside_root(logs):
    path = write(logs / "codex/rollout-aa.jsonl", codex_rows(logs))
    with pytest.raises(ValueError):
        history.read_history("codex", path, "bb", logs)
    with pytest.raises(ValueError):
        history.read_history("codex", path, "aa", logs.parent)
    with pytest.raises(ValueError):
        history.read_history(
            "codex", write(logs / "outside.jsonl", codex_rows(logs)), "aa", logs
        )
    for sid in ("", "bb", "*", "../aa"):
        with pytest.raises(ValueError):
            history.find_history("codex", sid, logs)
    write(logs / "codex/archive/rollout-aa.jsonl", codex_rows(logs))
    with pytest.raises(ValueError, match="ambiguous"):
        history.find_history("codex", "aa", logs)


def test_conflicting_headers_or_broken_lines(logs):
    path = write(
        logs / "codex/rollout-aa.jsonl", codex_rows(logs) + codex_rows(logs, "bb")
    )
    with pytest.raises(ValueError, match="ambiguous"):
        history.read_history("codex", path, "aa", logs)
    write(path, codex_rows(logs))
    path.write_bytes(path.read_bytes() + b'{"type":')
    with pytest.raises(ValueError, match="partial"):
        history.read_history("codex", path, "aa", logs)
