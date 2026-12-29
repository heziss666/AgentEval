"""Read only the supported Judge secrets. Never export them to child processes."""

import os
from pathlib import Path

VARS = {
    "deepseek": "DEEPSEEK_JUDGE_API_KEY",
    "qwen": "DASHSCOPE_API_KEY",
    "kimi": "MOONSHOT_API_KEY",
}
ENV_FILE = Path(__file__).resolve().parents[1] / ".env"


def stored(provider):
    name = VARS[provider]
    try:
        lines = ENV_FILE.read_text(encoding="utf-8-sig").splitlines()
    except (OSError, UnicodeError):
        return ""
    for line in lines:
        key, sep, value = line.partition("=")
        if sep and key.strip() == name:
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
                value = value[1:-1].strip()
            return (
                value
                if value.isascii() and value.isprintable() and " " not in value
                else ""
            )
    return ""


def token(provider):
    return os.environ.get(VARS[provider], "").strip() or stored(provider)
