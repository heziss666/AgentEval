"""DeepSeek official API with the existing line-based Judge protocol."""

import os

from . import credentials, line_api
from .scoring import result

URL = "https://api.deepseek.com"
MODEL = "deepseek-v4-pro"
VERSION = "deepseek-lines-1"


def config(url, model):
    cfg = dict(
        endpoint=url,
        provider="deepseek",
        model=model,
        version=VERSION,
        ready=url == URL and model == MODEL and bool(credentials.token("deepseek")),
        thinking={"type": "enabled"},
        reasoning_effort="high",
        response_format="json_object",
    )
    if os.getenv("AGENTEVAL_MAIN_FULL_TEXT") == "1":
        cfg["main_full_text_limit"] = 220000
    return cfg


def ask(cfg, task, group, item, docs, unique, client, halt):
    if not cfg["ready"] or not config(cfg["endpoint"], cfg["model"])["ready"]:
        return result("ERROR", "DeepSeek 官方接口、模型或密钥未就绪", route="Judge")
    return line_api.ask(
        cfg,
        task,
        group,
        item,
        docs,
        unique,
        client,
        halt,
        token=credentials.token("deepseek"),
        params={
            "thinking": cfg["thinking"],
            "reasoning_effort": cfg["reasoning_effort"],
        },
        label="DeepSeek",
        prefix="deepseek",
    )
