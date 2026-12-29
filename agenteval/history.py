"""Read only the public tool events of an exactly bound local session."""

import json
import os
from pathlib import Path

from .artifacts import regular
from .runtime import _identifier, event, same_cwd, tool_call

MAX_BYTES = 64 * 1024**2
MAX_LINE = 4 * 1024**2


def matches(expected: tuple, header: tuple) -> bool:
    return len(expected) == 4 and all(expected) and expected == header


def _root(agent):
    if agent not in ("codex", "dsh"):
        raise ValueError("unsupported: 未知 Agent")
    home = Path(os.getenv(agent.upper() + "_HOME", Path.home() / ("." + agent)))
    root = Path(os.getenv(f"AGENTEVAL_{agent.upper()}_HISTORY", home / "sessions"))
    if not root.is_absolute():
        raise ValueError("unsupported: 日志根目录必须为绝对路径")
    return root.resolve()


def _chunks(handle, compressed):
    if not compressed:
        while block := handle.read(65536):
            yield block
        return
    try:
        import zstandard
    except ImportError as exc:
        raise ValueError("unsupported: 缺少 zstandard") from exc

    # Each DSH log may contain multiple zstd frames. A stream reader silently
    # accepts some truncated final frames; check eof explicitly for each.
    try:
        context = zstandard.ZstdDecompressor(max_window_size=64 * 1024**2)
        frame = None
        while data := handle.read(256):
            while data:
                if frame is None or frame.eof:
                    frame = context.decompressobj()
                yield frame.decompress(data)
                data = frame.unused_data
        if frame is not None and not frame.eof:
            raise ValueError("partial: 压缩帧不完整")
    except zstandard.ZstdError as exc:
        raise ValueError("partial: 压缩流损坏") from exc


def _rows(handle, compressed):
    buf = bytearray()
    total = 0
    for block in _chunks(handle, compressed):
        start = 0
        while start < len(block):
            end = block.find(b"\n", start)
            piece = block[start:] if end < 0 else block[start : end + 1]
            total += len(piece)
            if total > MAX_BYTES or len(buf) + len(piece) > MAX_LINE:
                raise ValueError("partial: 日志超出读取上限")
            buf.extend(piece)
            if end < 0:
                break
            yield _decode(buf)
            buf.clear()
            start = end + 1
    if buf:
        yield _decode(buf)


def _decode(line):
    try:
        obj = json.loads(line)
        if isinstance(obj, dict) and isinstance(obj.get("type"), str):
            return obj
    except (ValueError, RecursionError):
        pass
    raise ValueError("partial: 无效 JSONL 记录")


def _header(agent, row, session_id, cwd):
    if agent == "codex" and row.get("type") == "session_meta":
        data = row.get("payload")
        if not isinstance(data, dict):
            raise ValueError("unsupported: Codex 头部不完整")
        if data.get("session_id", session_id) != session_id:
            raise ValueError("ambiguous: 会话标识冲突")
    elif agent == "dsh" and row.get("type") == "session" and row.get("version") == 4:
        data = row
    else:
        raise ValueError("unsupported: 会话版本或头部不支持")
    if data.get("id") != session_id or not same_cwd(data.get("cwd"), cwd.absolute()):
        raise ValueError("ambiguous: 会话 ID 或工作目录不符")


def _codex(row):
    if row["type"] != "response_item":
        return
    item = row.get("payload", {})
    kind, cid = item.get("type"), item.get("call_id")
    if kind in ("function_call", "custom_tool_call"):
        return tool_call(
            item.get("name"), item.get("arguments", item.get("input")), cid
        )
    if kind in ("function_call_output", "custom_tool_call_output"):
        output = item.get("output")
        if isinstance(output, list):
            output = " ".join(
                x.get("text", "")
                for x in output
                if isinstance(x, dict)
                and x.get("type") in ("text", "input_text", "output_text")
                and isinstance(x.get("text"), str)
            )
        return event("tool_result", output, cid)


def _dsh(row):
    data = row.get("data", {})
    if row["type"] == "tool/call":
        return tool_call(data.get("name"), data.get("arguments"), data.get("callId"))
    if row["type"] == "tool/result" and row.get("surfaceOp", "append") == "append":
        message = data.get("message", {})
        text = "".join(
            item["text"]
            for item in message.get("content", [])
            if item.get("type") == "text" and isinstance(item.get("text"), str)
        )
        return event(
            "tool_error" if message.get("isError") else "tool_result",
            text,
            message.get("toolCallId"),
            data.get("meta", {}).get("truncated"),
        )


def _read(agent, path, session_id, cwd, header_only):
    if not _identifier(session_id):
        raise ValueError("missing: 缺少有效会话 ID")
    root = _root(agent)
    if not path.is_absolute() or not path.resolve().is_relative_to(root):
        raise ValueError("unsupported: 超出日志目录")
    compressed = agent == "dsh" and path.name.endswith(".jsonl.zstd")
    if not compressed and path.suffix != ".jsonl":
        raise ValueError("unsupported: 日志格式不支持")
    try:
        info = regular(path, 128 * 1024**2)
        with path.open("rb") as fp:
            if not os.path.samestat(info, os.fstat(fp.fileno())):
                raise ValueError("partial: 日志文件已改变")
            rows = _rows(fp, compressed)
            _header(agent, next(rows, {}), session_id, cwd)
            if header_only:
                return []
            events = []
            project = _codex if agent == "codex" else _dsh
            for row in rows:
                if row["type"] in ("session_meta", "session"):
                    _header(agent, row, session_id, cwd)
                if projected := project(row):
                    if len(events) >= 5000:
                        raise ValueError("partial: 事件过多")
                    events.append(projected)
            return events
    except (OSError, TypeError, AttributeError, KeyError) as exc:
        raise ValueError("partial: 无法读取会话") from exc


def read_history(agent: str, path: Path, session_id: str, cwd: Path) -> list[dict]:
    return _read(agent, path, session_id, cwd, False)


def find_history(agent: str, session_id: str, cwd: Path) -> Path:
    root = _root(agent)
    if not _identifier(session_id):
        raise ValueError("missing: 缺少有效会话 ID")
    if agent == "codex":
        candidates = (
            p
            for p in root.rglob(f"*{session_id}.jsonl")
            if p.stem == session_id or p.stem.endswith("-" + session_id)
        )
    else:
        candidates = root.rglob(f"{session_id}/session.v*.jsonl*")
    found = None
    for path in candidates:
        _read(agent, path, session_id, cwd, True)
        if found:
            raise ValueError("ambiguous: 多个候选会话")
        found = path
    if not found:
        raise ValueError("missing: 未找到精确匹配的日志")
    return found
