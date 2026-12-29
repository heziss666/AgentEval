"""One-session Beijing Judge launch. Never persist the key or pass it as an argument."""

import getpass
import os
import sys

from agenteval import qwen_judge, judge
from agenteval.store import config


def configure():
    config()
    os.environ.setdefault("AGENTEVAL_JUDGE_URL", qwen_judge.URL)
    os.environ.setdefault("AGENTEVAL_JUDGE_MODEL", qwen_judge.MODEL)
    os.environ.setdefault("AGENTEVAL_MAIN_FULL_TEXT", "1")
    cfg = judge.config()
    if not qwen_judge.beijing(cfg["endpoint"]) or cfg["model"] != qwen_judge.MODEL:
        raise SystemExit("请检查北京百炼接口及 qwen-plus 配置。")
    if not cfg["ready"]:
        if not sys.stdin.isatty():
            raise SystemExit("请在本机终端中设置 DASHSCOPE_API_KEY。")
        token = getpass.getpass("北京百炼 API Key（本次使用，输入不显示） ").strip()
        if not token:
            raise SystemExit("没有输入密钥，未启动。")
        os.environ["DASHSCOPE_API_KEY"] = token


if __name__ == "__main__":
    from launch import main, owns_port

    if owns_port(8516):
        raise SystemExit("请先关闭原有 AgentEval 服务和 Worker，再从此窗口启动。")
    configure()
    sys.argv = [sys.argv[0], "--open", "--seed"]
    main()
