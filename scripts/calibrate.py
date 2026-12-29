import argparse
import json
from pathlib import Path
from agenteval.store import config
from agenteval.calibration import evaluate


def main():
    p = argparse.ArgumentParser(description="对 24 条独立人工标注做两轮无缓存校准")
    p.add_argument("--labels", type=Path, default=Path("data/calibration.jsonl"))
    p.add_argument("--rounds", type=int, choices=[2], default=2)
    p.add_argument("--no-cache", action="store_true")
    args = p.parse_args()
    config()
    records = [
        json.loads(line)
        for line in args.labels.read_text("utf-8-sig").splitlines()
        if line.strip()
    ]
    print(json.dumps(evaluate(records), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
