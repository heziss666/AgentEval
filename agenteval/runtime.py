"""Local CLI adapters. Raw transcripts, stderr and model reasoning stay out of the DB."""

from collections.abc import Callable
import json
import os
from pathlib import Path
import re
import shutil
import tempfile

from . import _process
from .artifacts import read_file

CODEX_DEFAULT = "gpt-6.1-terra"
CODEX_EFFORT = "high"


def model_label(model):
    if model == CODEX_DEFAULT:
        return "GPT-6.1 Terra · 高（high）"
    return model or "使用本机默认模型"


def _desktop_entry():
    if os.name != "nt":
        return None
    import winreg

    uninstall = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(hive, uninstall) as root:
                for index in range(winreg.QueryInfoKey(root)[0]):
                    try:
                        with winreg.OpenKey(root, winreg.EnumKey(root, index)) as key:
                            name = winreg.QueryValueEx(key, "DisplayName")[0]
                            if not re.fullmatch(r"DSH Desktop(?: [\d.]+)?", name):
                                continue
                            icon = winreg.QueryValueEx(key, "DisplayIcon")[0]
                            folder = Path(icon.split(",")[0].strip('"')).parent
                            entry = (
                                folder
                                / "resources/app/node_modules/@deepseek-ai/dsh/lib/bin.js"
                            )
                            if entry.is_file():
                                return str(entry)
                    except OSError:
                        continue
        except OSError:
            continue


def _absolute(value, suffix):
    path = Path(value or "")
    if not path.is_absolute() or not path.is_file() or path.suffix.lower() != suffix:
        raise ValueError("CLI unavailable")
    return str(path)


def _exe(name):
    suffix = ".exe" if os.name == "nt" else ""
    return _absolute(
        os.getenv("AGENTEVAL_" + name.upper()) or shutil.which(name + suffix), suffix
    )


def _prefix(agent):
    if agent == "codex":
        return [_exe("codex")]
    if agent != "dsh":
        raise ValueError("Unknown agent")
    js = os.getenv("AGENTEVAL_DSH_JS")
    if not js:
        try:
            return [_exe("dsh")]
        except ValueError:
            if os.getenv("AGENTEVAL_DSH"):
                raise
            js = _desktop_entry()
    return [_exe("node"), _absolute(js, ".js")]


def _env(agent, check=False):
    names = (
        "PATH SYSTEMROOT WINDIR COMSPEC PATHEXT TEMP TMP USERPROFILE APPDATA "
        "LOCALAPPDATA HOMEDRIVE HOMEPATH HOME USERNAME PROGRAMDATA PROGRAMFILES "
        "PROGRAMFILES(X86) PROGRAMW6432 OS PROCESSOR_ARCHITECTURE NUMBER_OF_PROCESSORS "
        "LANG LC_ALL SYSTEMDRIVE USERDOMAIN COMPUTERNAME PUBLIC "
        "USERDOMAIN_ROAMINGPROFILE LOGONSERVER ALLUSERSPROFILE"
    ).split()
    if agent == "codex":
        names.extend(
            [
                "CODEX_WINDOWS_SANDBOX_PACKAGE_FAMILY",
                "CODEX_WINDOWS_REGISTERED_CORE",
                "CODEX_POWERSHELL_PATH",
            ]
        )
    if not check:
        names += (
            ["CODEX_HOME", "OPENAI_API_KEY"]
            if agent == "codex"
            else ["DSH_HOME", "DEEPSEEK_API_KEY"]
        )
    return {name: os.environ[name] for name in names if name in os.environ}


def discover(agent: str) -> dict:
    result = {
        "available": False,
        "version": "",
        "path": "",
        "detail": "未找到可用的 CLI",
    }
    try:
        prefix = _prefix(agent)
        result["path"] = prefix[-1]
        result["detail"] = "版本或帮助检查失败"
        with tempfile.TemporaryDirectory() as tmp:
            env = _env(agent, check=True)
            env["DSH_HOME" if agent == "dsh" else "CODEX_HOME"] = tmp
            help_args = (
                ["--profile", "headless", "--help"]
                if agent == "dsh"
                else ["exec", "--help"]
            )
            for args in (["--version"], help_args):
                buf = bytearray()
                code, stopped = _process.run(
                    prefix + args,
                    tmp,
                    env,
                    b"",
                    20,
                    lambda: False,
                    lambda line: buf.extend(line[: 65536 - len(buf)]),
                )
                if code or stopped:
                    return result
                if args == help_args:
                    if b"--json" not in buf:
                        return result
                else:
                    match = re.search(rb"\b\d+\.\d+\.\d+[-\w.]*", buf)
                    if not match:
                        return result
                    result["version"] = match[0][:80].decode("ascii")
        result.update(available=True, detail="版本与帮助可用，登录和读写能力须另行验证")
    except Exception:
        pass
    return result


def _identifier(value):
    if isinstance(value, str) and re.fullmatch(r"[\w.-]{1,160}", value, re.ASCII):
        if value not in (".", "..") and not re.match(
            r"(?:sk-|ghp_|github_pat_)", value
        ):
            return value
    return ""


def session_key(agent, row):
    kind, key = {
        "codex": ("thread.started", "thread_id"),
        "dsh": ("session", "sessionId"),
    }[agent]
    if row.get("type") == kind:
        return _identifier(row.get(key)) or None


def same_cwd(candidate, cwd):
    if not isinstance(candidate, str) or not Path(candidate).is_absolute():
        return False

    # Normalize local paths lexically. Never follow a UNC path from a log.
    def normalize(path):
        return os.path.normcase(os.path.normpath(str(path).removeprefix("\\\\?\\")))

    return normalize(candidate) == normalize(cwd)


_SECRET = re.compile(
    r"(?i)authorization|bearer\s|cookie|password|passwd|api[ _-]?key|credential|private key"
    r"|access[ _-]?key|secret|token|sk-[\w-]{6}|gh[pousr]_|github_pat_|eyJ[\w-]+\."
    r"|https?://\S+:[^/\s]+@|<think|reasoning|system[ _-]?prompt"
)


def event(kind, summary, call_id="", truncated=False):
    if not isinstance(summary, str):
        summary = ""
    cut = bool(truncated or len(summary) > 1200)
    if _SECRET.search(summary[:1280]):
        summary = "[敏感内容已隐藏]"
    summary = summary[:1200]
    return {
        "kind": kind,
        "summary": " ".join(summary.split()),
        "call_id": _identifier(call_id),
        "truncated": cut,
    }


def tool_call(name, args, call_id, truncated=False):
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except (ValueError, RecursionError):
            args = {}
    fields = (
        "command",
        "cmd",
        "path",
        "file_path",
        "pattern",
        "query",
        "filename",
        "file",
    )
    values = (
        [args[k] for k in fields if isinstance(args.get(k), str)]
        if isinstance(args, dict)
        else []
    )
    return event(
        "tool_call", " ".join([_identifier(name), *values]), call_id, truncated
    )


_TOKENS = {
    "inputTokens": "input_tokens",
    "outputTokens": "output_tokens",
    "cacheReadTokens": "cached_input_tokens",
    "cacheWriteTokens": "cache_write_tokens",
    "totalTokens": "total_tokens",
    "reasoningTokens": "reasoning_tokens",
}


def _diagnosis(value):
    """Classify structured failures locally, never return the provider's message."""
    if isinstance(value, dict):
        value = f"{value.get('code', '')} {value.get('message', '')}"
    if not isinstance(value, str):
        return ""
    if re.search(
        r"credential|unauthorized|authentication|api[ _-]?key|\b401\b", value, re.I
    ):
        return "缺少或无法验证模型凭据"
    if re.search(
        r"rate[ _-]?limit|quota|\b429\b|insufficient[ _-]?balance", value, re.I
    ):
        return "模型限流或额度不足"
    if re.search(
        r"network|connect|timeout|timed out|fetch failed|ENOTFOUND", value, re.I
    ):
        return "模型网络连接异常"
    return ""


class _Run:
    def __init__(self, agent, cwd, emit):
        self.agent, self.cwd, self.emit = agent, cwd, emit
        self.session = self.final = self.diagnosis = ""
        self.conflict = self.partial = self.ended = self.failed = False
        self.usage = None
        self.count = 0
        self.sandbox_error = False

    def add(self, item):
        if self.count >= 5000 or self.conflict:
            self.partial = True
            return
        self.count += 1
        try:
            self.emit(item)
        except Exception:
            self.partial = True

    def tokens(self, usage):
        values = {}
        if isinstance(usage, dict):
            for src, dest in _TOKENS.items():
                value = usage.get(src, usage.get(dest))
                if type(value) is int and 0 <= value < 2**53:
                    values[dest] = value
        if self.usage is None:
            self.usage = values
        else:
            self.usage = {
                k: self.usage[k] + v for k, v in values.items() if k in self.usage
            }

    def accept(self, line):
        try:
            row = json.loads(line)
            if not isinstance(row, dict):
                raise ValueError
            kind = row.get("type")
            if kind == ("session" if self.agent == "dsh" else "thread.started"):
                sid = session_key(self.agent, row)
                if not sid or self.session and self.session != sid:
                    self.conflict = True
                elif self.agent == "dsh" and not same_cwd(row.get("cwd"), self.cwd):
                    self.conflict = True
                else:
                    self.session = sid
            elif kind in ("error", "turn.failed"):
                self.failed = True
                self.diagnosis = _diagnosis(row.get("error", row)) or self.diagnosis
                self.add(event("error", self.diagnosis or "CLI 运行错误"))
            elif self.agent == "dsh":
                self.dsh(kind, row)
            else:
                self.codex(kind, row)
        except (ValueError, AttributeError, TypeError, RecursionError):
            self.partial = True

    def dsh(self, kind, row):
        if kind == "status":
            phase = row.get("phase")
            if phase == "turn_start":
                self.ended = False
            if phase == "step_end":
                self.tokens(row.get("usage"))
            if phase == "turn_end":
                reason = row.get("reason")
                if isinstance(reason, dict):
                    self.diagnosis = _diagnosis(reason.get("error")) or self.diagnosis
                    reason = reason.get("kind")
                self.ended = reason == "completed"
                self.failed |= reason in ("error", "aborted", "failed")
                self.add(event("status", "turn_end " + _identifier(reason)))
        elif kind == "tool_call":
            self.add(
                tool_call(
                    row.get("tool"),
                    row.get("input"),
                    row.get("callId"),
                    row.get("truncated"),
                )
            )
        elif kind == "tool_result":
            status = "tool_error" if row.get("status") == "error" else "tool_result"
            self.add(
                event(
                    status, row.get("result"), row.get("callId"), row.get("truncated")
                )
            )
        elif kind == "final" and isinstance(row.get("text"), str):
            self.final = row["text"]

    def codex(self, kind, row):
        if kind == "turn.started":
            self.ended = False
        elif kind == "turn.completed":
            self.ended = True
            self.tokens(row.get("usage"))
            self.add(event("status", "turn.completed"))
        elif kind in ("item.started", "item.completed"):
            item = row.get("item", {})
            category, cid = item.get("type"), item.get("id")
            if (
                category == "agent_message"
                and kind == "item.completed"
                and isinstance(item.get("text"), str)
            ):
                self.final = item["text"]
                if self.sandbox_error and re.search(
                    r"blocked|cannot|could not|unable|无法|未能", self.final, re.I
                ):
                    self.failed = True
                    self.diagnosis = "本机沙箱未能启动，请检查运行环境"
            elif category in (
                "command_execution",
                "mcp_tool_call",
                "file_change",
                "web_search",
            ):
                if kind == "item.started":
                    self.add(
                        tool_call(
                            item.get("tool", category), item.get("arguments", item), cid
                        )
                    )
                else:
                    error = item.get("exit_code") or item.get("status") == "failed"
                    text = item.get("aggregated_output", item.get("status", category))
                    if (
                        error
                        and isinstance(text, str)
                        and re.search(
                            r"orchestrator_helper_exit_nonzero|provisioning service is unavailable|sandbox setup failed",
                            text,
                            re.I,
                        )
                    ):
                        self.sandbox_error = True
                    if category == "file_change":
                        text = " ".join(
                            c.get("path", "") for c in item.get("changes", [])
                        )
                    self.add(
                        event(
                            "tool_error" if error else "tool_result",
                            text,
                            cid,
                            item.get("truncated"),
                        )
                    )


def execute(
    agent: str,
    cwd: Path,
    prompt: str,
    timeout: int,
    cancelled: Callable[[], bool],
    emit: Callable[[dict], None],
    model: str = "",
) -> dict:
    cwd = cwd.absolute()
    run = _Run(agent, cwd, emit)
    state, error = "failed", "无法启动或绑定受控进程，请检查 CLI 和运行环境"
    try:
        if cancelled():
            state, error = "cancelled", "已取消"
        elif model and (
            agent != "codex" or not re.fullmatch(r"[\w][\w./:-]{0,127}", model)
        ):
            error = "模型参数不受支持，DSH headless 仅使用默认模型"
        else:
            with tempfile.TemporaryDirectory() as tmp:
                dest = Path(tmp) / "final.txt"
                args = _prefix(agent)
                if agent == "codex":
                    args += [
                        "exec",
                        "--json",
                        "--sandbox",
                        "workspace-write",
                        "--skip-git-repo-check",
                        "--output-last-message",
                        str(dest),
                    ]
                    if os.environ.get("AGENTEVAL_CODEX_MXC") == "1":
                        args += ["-c", "windows.sandbox=mxc"]
                    if model:
                        args += ["--model", model]
                    if model == CODEX_DEFAULT:
                        args += ["-c", f'model_reasoning_effort="{CODEX_EFFORT}"']
                else:
                    args += ["--profile", "headless", "--json"]
                code, stop = _process.run(
                    args + ["-"],
                    cwd,
                    _env(agent),
                    prompt.encode("utf-8"),
                    timeout,
                    cancelled,
                    run.accept,
                )
                if stop:
                    state, error = (
                        stop,
                        {
                            "timed_out": "超时",
                            "cancelled": "已取消",
                            "interrupted": "CLI 输出超限或管道中断",
                        }[stop],
                    )
                elif code or run.failed:
                    error = f"{run.diagnosis or 'CLI 报错或退出异常'}（退出码 {code}）"
                elif not run.ended:
                    state, error = "interrupted", "缺少可确认的成功终态"
                else:
                    if agent == "codex" and dest.exists():
                        run.final = read_file(dest.parent, dest.name)
                    state, error = "succeeded", ""
    except Exception:
        state = "failed"
    trace = "ready" if run.count else "missing"
    if run.partial or (run.count and not run.session):
        trace = "partial"
    if run.conflict:
        trace = "ambiguous"
    return {
        "state": state,
        "final": run.final,
        "session_id": "" if run.conflict else run.session,
        "error": error,
        "usage": run.usage or {},
        "trace_status": trace,
    }
