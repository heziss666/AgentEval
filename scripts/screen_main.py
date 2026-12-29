"""Evaluate format fit only. No Agent, Judge or writes to the live task catalog."""

import argparse
from collections import Counter
import csv
from decimal import Decimal
from hashlib import sha256
import io
import json
from pathlib import Path
import re
import sqlite3
from urllib.request import urlopen

from agenteval import benchmark as b, xlsx

PLAN = json.loads((b.ROOT / "datasets/main_screen.json").read_text("utf8"))
ROOT = b.ROOT / "data" / "screen-p1"
TEXT = {".txt", ".csv", ".tsv", ".json", ".yaml", ".yml", ".md"}
OUTSIDE = re.compile(
    r"\b(docx|word|pptx|slides?|ipynb|notebook|pdf|charts?|plots?|visualizations?|gist)\b",
    re.I,
)


def shortlist():
    if (
        PLAN["revision"] != b.MANIFEST["revision"]
        or PLAN["main_sha256"] != b.MANIFEST["hashes"]["tasks.parquet"]
    ):
        raise ValueError("固定版本变化")
    main = b.explore("main")
    pool = {t["task_id"]: t for t in main}
    picks = {v["task_id"]: k for k, v in enumerate(PLAN["candidates"], 1)}
    for v in PLAN["candidates"]:
        t = pool[v["task_id"]]
        g = json.loads(t["rubric_json"])["rubrics"]
        if (
            b.digest(t) != v["source_sha256"]
            or list(v["inputs"]) != t["reference_files"]
            or (
                len(g),
                sum(len(x["criterion"]) for x in g),
                sum(x["weight"] for x in g),
            )
            != (v["groups"], v["criteria"], v["weight"])
        ):
            raise ValueError("候选文件、题面或评分条件发生变化")
    live = {b.MANIFEST["tasks"][k][0] for k in b.MANIFEST["main_tasks"]}
    result = []
    for t in main:
        key = t["task_id"]
        types = {Path(n).suffix.lower() for n in t["reference_files"]}
        extra = types - TEXT - {".xlsx", ".db"}
        prompt = t["prompt"].split("Local Reference Files:")[0]
        hints = sorted(set(OUTSIDE.findall(prompt.lower())))
        if key in live:
            reason = "已接入"
        elif key in picks:
            reason = "候选"
        elif extra:
            reason = "其他输入格式"
        elif hints:
            reason = "另需核查文档、图表或外部交付"
        elif "conditional formatting" in prompt.lower():
            reason = "需要验证条件格式"
        elif key == "social_science_research_assistants__task2":
            reason = "依赖动态数据和大型明细表"
        elif key == "data_entry_keyers__task2":
            reason = "依赖指定版本外部编码库"
        elif key == "biostatisticians__task1":
            reason = "另需外部计算器和监管资料"
        elif key == "petroleum_engineers__task1":
            reason = "另需外部生产数据"
        else:
            reason = "其他依赖待核查"
        gs = json.loads(t["rubric_json"])["rubrics"]
        result.append(
            dict(
                task_id=key,
                files=len(t["reference_files"]),
                types=sorted(types),
                hints=hints,
                groups=len(gs),
                conditions=sum(len(g["criterion"]) for g in gs),
                weight=sum(g["weight"] for g in gs),
                reason=reason,
                priority=picks.get(key),
            )
        )
    return result


def getfile(rel, url, expected, fetch):
    root = ROOT.resolve()
    path = (root / rel).resolve()
    if not path.is_relative_to(root) or not url.startswith("https://"):
        raise ValueError("路径或地址不符")
    if not path.exists():
        if not fetch:
            raise ValueError("缺少候选材料，请用 --fetch 获取 " + rel)
        with urlopen(url, timeout=65) as resp:
            raw = resp.read(32 * 1024**2 + 1)
        if sha256(raw).hexdigest() != expected:
            raise ValueError("上游内容已变化 " + rel)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as f:
            f.write(raw)
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != expected:
        raise ValueError("本地文件摘要不符 " + rel)
    return raw


def checks(books, files):
    metrics = {}

    def number(sheet, addr):
        kind, v = books["vendor_hardware_quote.xlsx"].cells[sheet, addr]
        if kind != "number":
            raise ValueError(addr)
        return v

    summary = "Quote Summary"
    spec = "Technical Specifications"
    subtotal = sum(number(summary, f"E{k}") for k in range(6, 16))
    if subtotal != number(summary, "E17"):
        raise ValueError("报价小计")
    watts = sum(number(spec, f"D{k}") for k in range(9, 13))
    diff = number(spec, "D13") - watts
    units = number(summary, "D7")
    metrics["compute"] = dict(
        subtotal=subtotal,
        component_watts=watts,
        listed_watts=number(spec, "D13"),
        difference=diff,
        nodes=units,
        aggregate_difference_watts=units * diff,
    )
    raw = files["Reinforcement_Schedule_Template.csv"].decode("utf-8-sig")
    bars = {}
    for r in csv.reader(io.StringIO(raw)):
        if r and r[0] in ("WW-1", "WW-2"):
            weight = Decimal(r[7]) * Decimal(r[8])
            if weight.quantize(Decimal("0.01")) != Decimal(r[9]):
                raise ValueError("模板重量异常")
            bars[r[0]] = str(weight.quantize(Decimal("0.01")))
    if set(bars) != {"WW-1", "WW-2"}:
        raise ValueError("钢筋行缺失")
    metrics["civil_lb"] = bars

    def query(name, sql):
        raw = files[name]
        if not raw.startswith(b"SQLite format 3\x00"):
            raise ValueError("无效数据库")
        conn = sqlite3.connect(":memory:")
        try:
            conn.deserialize(raw)
            conn.execute("pragma trusted_schema=off")
            conn.execute("pragma query_only=on")
            return conn.execute(sql).fetchall()
        finally:
            conn.close()

    metrics["purchasing"] = query(
        "vendor_history.db",
        """select vendor_code,sum(on_time),count(*),round(avg(quality_score),2),
       (select count(*) from warranty_claims w where w.vendor_id=v.vendor_id and resolution='pending')
       from vendors v join past_orders p on v.vendor_id=p.vendor_id group by v.vendor_id order by v.vendor_id""",
    )
    metrics["compute"]["survey"] = query(
        "researcher_computing_survey.db",
        "select count(distinct researcher_id),count(*) from computing_needs",
    )[0]
    return metrics


def inspect(fetch=False):
    rows = shortlist()
    books = {}
    files = {}
    for pick in PLAN["candidates"]:
        for rel, h in pick["inputs"].items():
            raw = getfile(rel, b.URL + rel, h, fetch)
            n = Path(rel).name
            if n in files:
                raise ValueError("同名候选材料")
            files[n] = raw
            if n.endswith(".xlsx"):
                books[n] = xlsx.inspect(raw)
        for n, v in pick["external"].items():
            raw = getfile("sources/" + n, v["url"], v["sha256"], fetch)
            if not raw.startswith(b"%PDF-"):
                raise ValueError("资料格式变化")
    return dict(
        revision=PLAN["revision"],
        stage="screen-only",
        agent_calls=0,
        judge_calls=0,
        totals=dict(Counter(r["reason"] for r in rows)),
        workbooks={name: book.summary() for name, book in books.items()},
        cross_checks=checks(books, files),
        candidates=PLAN["candidates"],
        inventory=rows,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="复查固定 Main 65 道原题和三个候选的附件。默认离线。"
    )
    parser.add_argument(
        "--fetch", action="store_true", help="按清单补齐缺少的公开材料，摘要变化则停"
    )
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = inspect(args.fetch)
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        args.output.write_text(text + "\n", "utf8")
    else:
        print(text)
