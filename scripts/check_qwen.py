"""Offline status by default. --probe sends one synthetic question, never a submission."""

import argparse
import json
from agenteval import judge, qwen_judge
from agenteval.store import config


def main():
    p = argparse.ArgumentParser()
    p.add_argument(
        "--probe", action="store_true", help="发送一条合成题，校验 API 和引文"
    )
    args = p.parse_args()
    config()
    cfg = judge.config()
    if cfg.get("provider") != "qwen-beijing" or not qwen_judge.beijing(cfg["endpoint"]):
        raise SystemExit("未选用千问北京接口，请检查本机配置")
    print(json.dumps({k: cfg[k] for k in ("provider", "model", "version", "ready")}))
    if not cfg["ready"]:
        print("尚未就绪。请核对模型，并在本机设置 DASHSCOPE_API_KEY 后重新启动。")
        if args.probe:
            raise SystemExit(2)
    elif args.probe:
        docs = {"sample.txt": "The total number of books is 17."}
        v = judge.ask(
            {"prompt": "Report the total number of books."},
            {"question": "Is the book count reported?"},
            {"id": "PROBE.01.01", "text": "States a total of 17 books."},
            docs,
        )
        if judge.automatic(v, docs)["decision"] != "PASS":
            raise SystemExit("合成题未通过。请求状态 " + str(v.get("attempts", [])))
        print("合成题与行号核验通过。")


if __name__ == "__main__":
    main()
