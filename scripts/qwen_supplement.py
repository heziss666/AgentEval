"""Main 05/06 Qwen supplement. Offline by default, never overwrites source scores."""

import argparse
from collections import Counter
import json
from pathlib import Path
import sqlite3

import httpx
from agenteval import (
    benchmark,
    diagnostic_runs as api,
    judge_archive,
    line_api,
    scoring,
    store,
    triple,
)
from scripts.main_review import prepare, load

EXPECTED = {
    "Hd": ["H.02.02", "H.02.03", "H.03.03", "H.04.01"],
    "Ld": ["L.05.01", "L.05.02", "L.05.03"],
    "Nc": ["N.04.01", "N.07.03", "N.07.04"],
    "Ec": ["E.02.02"],
    "Ed": ["E.01.02", "E.03.01"],
}


def plan(source):
    root = store.home()
    data, _, judges, _ = prepare(source, root)
    originals = judges["qwen"]
    failed = {
        code: sorted(k for k, v in r["rows"].items() if v["decision"] == "ERROR")
        for code, r in originals.items()
    }
    if {c: keys for c, keys in failed.items() if keys} != EXPECTED:
        raise ValueError("原始异常清单不匹配")
    jobs = {}
    with sqlite3.connect((root / "eval.sqlite3").as_uri() + "?mode=ro", uri=True) as db:
        for code, keys in EXPECTED.items():
            r = originals[code]
            folder = root / "three-judges" / r["experiment"] / r["id"]
            task = json.loads(
                db.execute(
                    "SELECT snapshot FROM run WHERE id=? AND exp=?",
                    (r["id"], r["experiment"]),
                ).fetchone()[0]
            )
            m = load(folder / "manifest.json")
            if (
                benchmark.digest(task) != m["task"]
                or benchmark.digest(m["docs"]) != m["digest"]
                or m["digest"] != r["document_hash"]
                or load(folder / "qwen.json")["rows"] != r["rows"]
            ):
                raise ValueError("原批次已变更")
            for g in task["groups"]:
                for i in g["items"]:
                    if i["id"] in keys:
                        jobs[i["id"]] = dict(
                            request=dict(task=task, group=g, item=i, docs=m["docs"])
                        )
    if len(jobs) != 13:
        raise ValueError("缺少评分项")
    cfg = dict(api.config("qwen"), triple_protocol=line_api.TRIPLE_PROTOCOL)
    stamp = benchmark.digest(
        [
            data["batch"],
            jobs,
            scoring.VERSION,
            {k: v for k, v in cfg.items() if k != "ready"},
        ]
    )
    return originals, jobs, cfg, stamp


def checked(row, key, docs, cfg):
    for rid in row["response_ids"]:
        meta, _ = judge_archive.read(rid, key, docs)
        if any(
            meta[f] != cfg[k]
            for f, k in [
                ("protocol", "triple_protocol"),
                ("model", "model"),
                ("provider", "provider"),
            ]
        ):
            raise ValueError("补评归档来源不匹配")
    if row["decision"] == "ERROR":
        return
    parsed = line_api.replay(row["response_ids"][-1], key, docs, advisory_refs=True)
    result = api.verdict(cfg, parsed, docs)
    if result != {
        k: v
        for k, v in row.items()
        if k not in ("elapsed_s", "attempts", "response_ids", "request_hashes")
    }:
        raise ValueError("与归档重放判定不一致")


def evaluate(source, run=False):
    original, jobs, cfg, stamp = plan(source)
    directory = store.home() / "qwen-supplement-v2"
    path = directory / "results.json"

    def resume():
        batch = triple.read(path) or dict(stamp=stamp, config=cfg, rows={})
        if batch["stamp"] != stamp or set(batch["rows"]) - jobs.keys():
            raise ValueError("补评配置或任务不匹配")
        for k, row in batch["rows"].items():
            checked(row, k, jobs[k]["request"]["docs"], cfg)
        return batch

    if not run:
        return original, jobs, resume()
    if not cfg["ready"]:
        raise ValueError("Qwen 未就绪")
    directory.mkdir(exist_ok=True)
    with triple.exclusive(directory / "run.lock"), httpx.Client() as client:
        batch = resume()
        for key, sample in jobs.items():
            if key in batch["rows"]:
                continue
            if batch.get("current"):
                raise ValueError("上次请求中断，请核对归档后再继续，防止重复计费")
            batch["current"] = key
            triple.write(path, batch)
            row = api.request("qwen", cfg, sample, client)
            batch["rows"][key] = row
            batch["current"] = None
            triple.write(path, batch)
            checked(row, key, sample["request"]["docs"], cfg)
            print(key, len(batch["rows"]), row["attempts"], flush=True)
            if any(
                s in row["attempts"]
                for s in ("HTTP 401", "HTTP 402", "HTTP 403", "HTTP 404", "HTTP 429")
            ):
                raise RuntimeError("Qwen 请求受限，已保存进度")
    return original, jobs, batch


def report(original, jobs, batch, out):
    from html import escape

    rows = batch["rows"]
    if set(rows) != set(jobs):
        raise ValueError("补评尚未完成")
    before = Counter(
        v["decision"] for r in original.values() for v in r["rows"].values()
    )
    after = before.copy()
    after["ERROR"] -= len(rows)
    after.update(v["decision"] for v in rows.values())
    usage = Counter()
    for row in rows.values():
        usage.update(row.get("usage", {}))

    def counts(c):
        return (
            f'{c["PASS"]} 项通过，{c["FAIL"]} 项未通过，{c["REVIEW"]+c["ERROR"]} 项待定'
        )

    warning_count = sum(bool(v.get("citation_issues")) for v in rows.values())
    decisions = Counter(v["decision"] for v in rows.values())
    parts = [
        """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Main 八题 · Qwen 补评</title>
<style>
body{margin:auto;max-width:1050px;padding:24px;background:#f7f9fa;color:#18354a;font:16px/1.7 system-ui}
h1,h2{color:#153947}h3{margin:0;font-size:17px}article,header{padding:18px;margin:10px 0;background:white;border:1px solid #d5e2e7;border-radius:10px}
p{margin:5px 0}summary{cursor:pointer;color:#315d78}b{color:#086d63}
strong{color:#994600}small{font-size:14px;color:#536577}details{overflow-wrap:anywhere}details p{font-size:15px}
</style><header><small>AgentEval　/　Main 05、06　/　Qwen Plus</small>
<h1>13 项独立补评</h1>
<p>使用原题与冻结交付重新询问 Qwen。原始 13 次判定无法还原。此次采用 files-first-v2，引用异常单列，其他字段仍须通过校验。</p>""",
        f"<p><b>本次补评　{counts(decisions)}。{warning_count} 项有引用异常。</b></p>",
        f"<p>原记录　{counts(before)}。<br>合并参考　{counts(after)}。</p>",
        "<p>合并参考保留原 412 项，仅用新版补齐旧版缺口。两个版本的提示词和引用规则不同，混合结果只用于分析。原批次和正式成绩均未改动。</p>",
        "<p>组内全部条件通过才得该组权重。原区间表示未决项可能造成的分数范围。补评理由来自模型，尚未经人工确认。</p>",
        f'<small>本批返回的成功请求用量为输入 {usage["prompt_tokens"]:,}，输出 {usage["completion_tokens"]:,} 词元。</small></header>',
    ]
    scores = {}
    names = {"PASS": "通过", "FAIL": "未通过", "ERROR": "错误", "REVIEW": "待定"}
    for code, keys in EXPECTED.items():
        r = original[code]
        prior = {k: v["decision"] for k, v in r["rows"].items()}
        task = jobs[keys[0]]["request"]["task"]
        old = scoring.summary(task, prior)
        if old != r["summary"]:
            raise ValueError("原始分数复算不一致")
        new = scoring.summary(task, {**prior, **{k: rows[k]["decision"] for k in keys}})
        scores[code] = dict(old=old, combined=new)
        combined = (
            new["score"]
            if new["score"] is not None
            else f'{new["lower"]}–{new["upper"]}'
        )
        parts.append(
            f'<h2>{escape(r["title"])} · {escape(r["agent"])}</h2><p>原区间 {old["lower"]}–{old["upper"]} 分　合并参考 {combined} 分</p>'
        )
        for key in keys:
            v = rows[key]
            criterion = r["criteria"][key]
            issue = "、".join(
                f"{k} × {n}" for k, n in v.get("citation_issues", {}).items()
            )
            note = (
                "<strong>引用异常　" + escape(issue) + "</strong>"
                if issue
                else "<small>未检出引用格式异常</small>"
            )
            parts.append(
                f'<article><h3>{key}　{escape(criterion["zh"])} · {names[v["decision"]]}</h3><p>{escape(v["reason"])}</p>{note}<details><summary>英文评分条件</summary><p>{escape(criterion["text"])}</p></details></article>'
            )
    out.mkdir(exist_ok=True, parents=True)
    (out / "03-Qwen补评结果.html").write_text(
        "\n".join(parts) + "</html>", encoding="utf8"
    )
    triple.write(
        out / "03-Qwen补评结果.json",
        dict(batch, summary=scores, before=before, combined=after),
    )
    print(counts(decisions), warning_count, usage)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--out", type=Path, help="补评全部归档后导出独立对照")
    parser.add_argument("--run", action="store_true", help="仅提交尚未执行的补评项")
    args = parser.parse_args()
    original, jobs, data = evaluate(args.source, args.run)
    if args.out:
        report(original, jobs, data, args.out)
    print(
        "原始交付",
        len(original),
        "补评范围",
        len(jobs),
        "已归档",
        len(data["rows"]),
        "状态",
        Counter(r["decision"] for r in data["rows"].values()),
    )


if __name__ == "__main__":
    main()
