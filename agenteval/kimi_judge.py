"""Mainland Moonshot API. Separate credentials and model settings from Qwen."""

import os
from . import credentials, line_api
from .scoring import result

URL = "https://api.moonshot.cn/v1"
MODEL = "kimi-k3.1-pro"
MODELS = (MODEL, "kimi-k3.2-flash")
VERSION = "kimi-lines-1"


def token():
    return credentials.token("kimi")


def config(url, model):
    cfg = dict(
        endpoint=url,
        provider="moonshot-cn",
        model=model,
        version=VERSION,
        ready=url == URL and model in MODELS and bool(token()),
        reasoning_effort="high",
        response_format="json_object",
    )
    if os.getenv("AGENTEVAL_MAIN_FULL_TEXT") == "1":
        cfg["main_full_text_limit"] = 220000
    return cfg


def ask(cfg, task, group, item, docs, unique, client, halt):
    if not cfg["ready"] or not config(cfg["endpoint"], cfg["model"])["ready"]:
        return result("ERROR", "Kimi 国内接口、模型或密钥未就绪", route="Judge")
    return line_api.ask(
        cfg,
        task,
        group,
        item,
        docs,
        unique,
        client,
        halt,
        token=token(),
        params={"reasoning_effort": cfg["reasoning_effort"]},
        label="Kimi",
        prefix="kimi",
    )
