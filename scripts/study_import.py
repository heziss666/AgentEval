"""Copy only the published review snapshots needed by the local task reader."""

import argparse
from pathlib import Path
import json
from agenteval.reading import CACHE

SOURCES = {
    "qwen_complete": "Main八题双端完整评测/qwen.json",
    "nine": "AgentEval-Qwen九题对照.json",
    "natural": "真实交付51条-双轮评分-v2.json",
    "blind7": "七题盲评-原始盲评.json",
    "review7": "七题盲评-复核后.json",
    "blind2": "人工校准记录.json",
    "review2": "复查后校准记录.json",
    "small": "AgentEval-Judge诊断/诊断结果.json",
    "main48": "Main八题人工盲评48项/48项最终复核与三位Judge分析/04-三位Judge逐项核对.json",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("outputs", type=Path)
    outputs = parser.parse_args().outputs
    data = {k: (outputs / v).read_bytes() for k, v in SOURCES.items()}
    obj = {k: json.loads(v) for k, v in data.items()}
    report = obj["qwen_complete"]
    if len(report) != 16 or len({r["id"] for r in report}) != 16:
        raise ValueError("八题报告的交付数不匹配")
    for k, n in dict(natural=51, main48=48, review2=24, blind2=24).items():
        if len(obj[k]["rows"]) != n:
            raise ValueError(k)
    if len(obj["nine"]["scores"]) != 18 or len(obj["nine"]["items"]) != 534:
        raise ValueError("九题数据不全")
    CACHE.mkdir(parents=True, exist_ok=True)
    for k, v in data.items():
        p = CACHE / (k + ".json")
        if p.exists() and p.read_bytes() != v:
            raise ValueError("已存在其他版本 " + p.name)
    for k, v in data.items():
        p = CACHE / (k + ".json")
        if not p.exists():
            p.write_bytes(v)


if __name__ == "__main__":
    main()
