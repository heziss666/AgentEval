"""Start the app with an ephemeral Moonshot key, or probe with a synthetic example."""

import argparse
import getpass
import os
import sys

from agenteval import judge, kimi_judge
from agenteval.store import config


def configure(model=kimi_judge.MODEL, *, offline=False):
    config()
    if model not in kimi_judge.MODELS:
        raise SystemExit("不支持的 Kimi 模型")
    os.environ.update(
        AGENTEVAL_JUDGE_MODEL=model,
        AGENTEVAL_JUDGE_URL=kimi_judge.URL,
        AGENTEVAL_MAIN_FULL_TEXT="1",
    )
    if not offline and not kimi_judge.token():
        if not sys.stdin.isatty():
            raise SystemExit("请在本机终端设置 MOONSHOT_API_KEY。")
        token = getpass.getpass("Kimi 国内 API Key（仅本次使用，输入不显示） ").strip()
        if not token:
            raise SystemExit("未输入密钥，已取消。")
        os.environ["MOONSHOT_API_KEY"] = token
    cfg = judge.config()
    if cfg.get("provider") != "moonshot-cn" or (not offline and not cfg["ready"]):
        raise SystemExit("Kimi 配置未生效。")
    return cfg


def main():
    from launch import main as launch, owns_port
    from agenteval.store import Store

    parser = argparse.ArgumentParser()
    parser.add_argument("--model", choices=kimi_judge.MODELS, default=kimi_judge.MODEL)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="离线检查配置")
    mode.add_argument(
        "--probe", action="store_true", help="发送一道合成题验证 Kimi 接口"
    )
    args = parser.parse_args()
    if not args.probe and not args.check:
        import time

        if owns_port(8516) or Store().many(
            "select id from health where id='worker' and created>?", time.time() - 16
        ):
            raise SystemExit("请先关闭现有 AgentEval 服务和 Worker。")
    cfg = configure(args.model, offline=args.check)
    print(
        "Kimi 国内 API",
        cfg["model"],
        cfg["reasoning_effort"],
        "已配置" if cfg["ready"] else "未设置 MOONSHOT_API_KEY",
    )
    if args.check:
        return
    if args.probe:
        docs = {"sample.txt": "There are 17 books."}
        v = judge.ask(
            {"prompt": "Give the book count."},
            {"question": "Correct count?"},
            {"id": "TEST.01", "text": "The count is 17."},
            docs,
        )
        if judge.automatic(v, docs)["decision"] != "PASS":
            raise SystemExit("合成校验未通过 " + str(v.get("attempts", [])))
        print("合成题与证据行验证通过")
        return
    sys.argv = [sys.argv[0], "--open", "--seed"]
    launch()


if __name__ == "__main__":
    main()
