import argparse
from agenteval.benchmark import prepare, MANIFEST
from scripts.screen_main import getfile, PLAN

if __name__ == "__main__":
    p = argparse.ArgumentParser(
        description="准备 JobBench Easy 和 Main 固定版本的已接入题目"
    )
    p.add_argument("--from-dir")
    p.add_argument(
        "--references", action="store_true", help="补齐同版公开 PDF 并验证摘要"
    )
    args = p.parse_args()
    if args.references:
        sources = [v["external"] for v in PLAN["candidates"]] + list(
            MANIFEST.get("mirrors", {}).values()
        )
        for source in sources:
            for name, ref in source.items():
                raw = getfile("sources/" + name, ref["url"], ref["sha256"], True)
                if not raw.startswith(b"%PDF-"):
                    raise ValueError("参考文件不是 PDF")
    for k, t in prepare(args.from_dir).items():
        print(
            t["split"],
            k,
            t["task_id"],
            len(t["groups"]),
            "groups",
            t["input_hash"][:12],
        )
