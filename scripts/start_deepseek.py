"""Explicit DeepSeek Judge session. Never persist the key or put it in a command line."""

import argparse
import getpass
import os
import sys
import time

from agenteval import credentials, deepseek_judge, judge
from agenteval.store import config, Store


def configure(offline=False):
    config()
    os.environ.update(
        AGENTEVAL_JUDGE_MODEL=deepseek_judge.MODEL,
        AGENTEVAL_JUDGE_URL=deepseek_judge.URL,
        AGENTEVAL_MAIN_FULL_TEXT="1",
    )
    if not offline and not credentials.token("deepseek"):
        if not sys.stdin.isatty():
            raise SystemExit("请在本机设置 DEEPSEEK_JUDGE_API_KEY。")
        key = getpass.getpass("DeepSeek API Key（仅本次使用，输入不显示） ").strip()
        if not key:
            raise SystemExit("未输入密钥，已取消。")
        os.environ["DEEPSEEK_JUDGE_API_KEY"] = key
    return judge.config()


def main():
    from launch import main as launch, owns_port

    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if not args.check and (
        owns_port(8516)
        or Store().many(
            "select id from health where id='worker' and created>?", time.time() - 16
        )
    ):
        raise SystemExit("请先关闭现有 AgentEval 服务和 Worker。")
    cfg = configure(args.check)
    print(
        cfg["model"],
        cfg["reasoning_effort"],
        "已配置" if cfg["ready"] else "未设置 DEEPSEEK_JUDGE_API_KEY",
    )
    if args.check:
        return
    if not cfg["ready"]:
        raise SystemExit("DeepSeek 配置未生效。")
    sys.argv = [sys.argv[0], "--open", "--seed"]
    launch()


if __name__ == "__main__":
    main()
