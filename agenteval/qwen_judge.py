"""Qwen Plus via Beijing Model Studio. Keep CLI evidence semantics, not its transport."""

import os
import re

from . import credentials, line_api
from .scoring import result

URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"
MODEL = "qwen-plus"
VERSION = "qwen-lines-2"


def beijing(url):
    return url == URL or bool(
        re.fullmatch(
            r"https://[a-z0-9][a-z0-9-]{0,62}\.cn-beijing\.maas\.aliyuncs\.com/compatible-mode/v1",
            url,
        )
    )


def _token():
    return credentials.token("qwen")


def config(url, model):
    cfg = dict(
        endpoint=url,
        provider="qwen-beijing",
        model=model,
        version=VERSION,
        ready=beijing(url) and model == MODEL and bool(_token()),
        enable_thinking=False,
        temperature=0,
        response_format="json_object",
    )
    if os.environ.get("AGENTEVAL_MAIN_FULL_TEXT") == "1":
        cfg["main_full_text_limit"] = 220000
    return cfg


def ask(cfg, task, group, item, docs, unique, client, halt):
    if not beijing(cfg["endpoint"]) or not cfg["ready"] or not _token():
        return result("ERROR", "千问北京接口或密钥未配置", route="Judge")
    return line_api.ask(
        cfg,
        task,
        group,
        item,
        docs,
        unique,
        client,
        halt,
        token=_token(),
        params={"enable_thinking": False, "temperature": 0},
        label="千问",
        prefix="qwen",
    )
