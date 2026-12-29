"""Read-only local report for independent three-provider results."""

import argparse
from html import escape
from datetime import datetime
from pathlib import Path

from agenteval import benchmark, scoring, triple
from agenteval.store import Store


def collect(db, ids, model):
    records = []
    for eid in ids:
        base = triple.folder(db, eid)
        for r in db.runs(eid):
            task = db.task(r["id"])
            dest = base / r["id"]
            manifest = triple.read(dest / "manifest.json")
            data = triple.read(dest / (model + ".json"))
            rows = data.get("rows", {})
            if data:
                docs = manifest["docs"]
                assert manifest["task"] == benchmark.digest(task)
                assert manifest["digest"] == benchmark.digest(docs)
                assert manifest["checksum"] == r["checksum"]
                assert data["config"]["model"] == triple.api.config(model)["model"]
                assert data["config"].get("triple_protocol") == manifest.get("triple_protocol")
                assert data["stamp"] == benchmark.digest(
                    [
                        manifest["task"],
                        manifest["digest"],
                        data["config"],
                        scoring.VERSION,
                    ]
                )
                for v in rows.values():
                    for ev in v.get("evidence") or []:
                        lines = docs[ev["file"]].splitlines()
                        assert ev["quote"] and ev["quote"] in "\n".join(
                            lines[ev["line_start"] - 1 : ev["line_end"]]
                        )
                    if v.get("citation_issues"):
                        assert data["config"].get("triple_protocol") == triple.line_api.TRIPLE_PROTOCOL
                        assert v["decision"] == v["suggestion"]
                    elif v["decision"] in ("PASS", "FAIL"):
                        assert v.get("evidence") or (
                            v["decision"] == "FAIL" and v["basis"] == "omission"
                        )
            summary = scoring.summary(task, {k: w["decision"] for k, w in rows.items()})
            if rows:
                assert summary == data["summary"]
            records.append(
                dict(
                    experiment=eid,
                    id=r["id"],
                    task=task["key"],
                    agent=r["agent"],
                    attempt=r["attempt"],
                    state=r["state"],
                    title=task["title"],
                    model=r["model"],
                    task_id=task["task_id"],
                    seconds=round(r["ended"] - r["started"])
                    if r["ended"] and r["started"]
                    else None,
                    error=r["error"],
                    inputs=task["input_hash"],
                    rubric=task["rubric_hash"],
                    references=list(task.get("mirrors", {})),
                    document_hash=manifest.get("digest"),
                    attachments=manifest.get("attachments", {}),
                    excluded=manifest.get("excluded", {}),
                    files={k: len(v) for k, v in manifest.get("docs", {}).items()},
                    criteria=scoring.criteria(task),
                    question=task["prompt"],
                    summary=summary,
                    rows=rows,
                    config=data.get("config"),
                    history=data.get("history", {}),
                )
            )
    return records


def fmt(record):
    if not record["rows"] or not record["summary"]["done"]:
        return "—"
    s = record["summary"]
    if s["score"] is None:
        return f"{s['lower']:.2f} – {s['upper']:.2f} *"
    return f"{s['score']:.2f}"


def h(value):
    return escape(str(value))


def detail(r, model, *, round_label=None):
    s = r["summary"]
    name = (
        r["title"]
        + " · "
        + r["agent"].upper()
        + " · "
        + (round_label or ("补跑" if r["attempt"] > 1 else "首轮"))
    )
    body = f'<details id="d{model}{r["id"]}"><summary>{h(name)}　{fmt(r)}</summary>'
    if r["error"]:
        body += f"<p>{h(r['error'])}。执行失败不记零分。</p>"
    body += (
        f"<details><summary>原始题面与交付清单</summary><pre>{h(r['question'])}</pre>"
    )
    for n, length in r["files"].items():
        a = r["attachments"].get(n, {})
        flags = " · ".join(a.get("flags", []))
        body += f"<p>{h(n)}　{length:,} 字符　{h(flags)}</p>"
    if r["excluded"]:
        body += "<p>已排除的中间文件　" + h("、".join(r["excluded"])) + "</p>"
    body += "</details>"
    if r["state"]!="succeeded":
        return body+"</details>"
    for group in s["groups"]:
        key = group["id"]
        body += f"<h4>{key}　通过 {group['passed']}/{group['n']} 项　权重 {group['weight']}　{status(group['state'])}</h4>"
        for k, item in r["criteria"].items():
            if k.split(".")[0] + k.split(".")[1] != key:
                continue
            v = r["rows"].get(k, {})
            marker = '<small>v2 补评　</small>' if k in r.get("overrides", {}) else ""
            anchor = f'i{model}{r["id"]}-{k}'
            body += f'<details class="item" id="{h(anchor)}"><summary>{status(v.get("decision"))}　{h(k)}　{marker}{h(item["zh"])}</summary><p class="original">{h(item["text"])}</p><p>{h(v.get("reason", ""))}</p>'
            if v.get("citation_issues"):
                body += '<p class="REVIEW">引用异常 · ' + h("、".join(v["citation_issues"])) + "。仅展示已核验的引用，实验判定保留。</p>"
            for a in v.get("evidence") or []:
                body += f"<small>{h(a['file'])}　正文第 {a['line_start']} 行</small><pre>{h(a['quote'])}</pre>"
            body += "</details>"
    return body + "</details>"


def status(v):
    word = {"PASS": "符合", "FAIL": "不符合", "ERROR": "异常", "REVIEW": "待核对"}.get(
        v, "未判"
    )
    return f'<span class="{h(v)}">{word}</span>'


def overview(records, model):
    body = f'<section id="{model}"><h2>{triple.NAMES[model]}</h2>'
    if any((r.get("config") or {}).get("triple_protocol") for r in records):
        warnings = sum(bool(v.get("citation_issues")) for r in records for v in r["rows"].values())
        body += f"<p>交付全文前置 · 有 {warnings} 项引用异常，已单独标记。实验判定与正式成绩分开记录。</p>"

    def used(r, metric):
        return sum(x.get("usage", {}).get(metric, 0) for x in r["rows"].values())

    inbound = sum(used(r, "prompt_tokens") for r in records)
    outbound = sum(used(r, "completion_tokens") for r in records)
    body += f"<p>有效响应记录　输入 {inbound:,} token　输出 {outbound:,} token。未计入未返回用量的失败与重试，未扣除缓存优惠，实际金额以服务商账单为准。</p>"
    body += '<div class="wrap"><table><thead><tr><th>原题</th><th>Agent</th><th>轮次</th><th>耗时</th><th>得分 / 区间</th><th>通过组</th><th>通过条件</th><th>未决</th><th>输入 token</th></tr></thead><tbody>'
    for r in records:
        s = r["summary"]
        passed = sum(g["state"] == "PASS" for g in s["groups"])
        rnd = "首轮" if r["attempt"] == 1 else "补跑 " + str(r["attempt"])
        if r["state"] != "succeeded":
            rnd += " · " + {
                "failed": "失败",
                "queued": "排队",
                "running": "执行中",
                "timed_out": "超时",
                "cancelled": "已取消",
                "interrupted": "已中断",
            }.get(r["state"], r["state"])
        if r["state"] != "succeeded":
            s = dict(s, passed="—")
            passed = "—"
        secs = r["seconds"]
        duration = f"{secs // 60}分{secs % 60:02}秒" if secs else "—"
        body += f'<tr><td><a href="#d{model}{r["id"]}">{h(r["title"])}</a></td><td>{r["agent"].upper()}</td><td>{h(rnd)}</td><td>{duration}</td><td><b>{fmt(r)}</b></td><td>{passed}/{len(s["groups"])}</td><td>{s["passed"]}/{s["n"]}</td><td>{s["n"] - s["done"] if r["state"] == "succeeded" else "—"}</td><td>{used(r, "prompt_tokens"):,}</td></tr>'
    body += "</tbody></table></div><p>点击题名定位至该次交付，展开查看分组、原条件、判定理由和引用。未执行成功的轮次没有评分。</p>"
    return body + "".join(detail(r, model) for r in records) + "</section>"


CSS = """body{font:15px/1.7 'Segoe UI','Microsoft YaHei',sans-serif;color:#19344a;max-width:1200px;margin:auto;padding:3vw;background:#f4f7fa}h1{font-size:clamp(24px,4vw,38px);line-height:1.25;margin:12px 0}h2{color:#125b68}small,.original{color:#526b7c}nav{position:sticky;top:0;background:#153349;display:flex;flex-wrap:wrap;gap:20px;padding:14px 22px;border-radius:10px;z-index:1}a{color:#075e78;text-decoration:none}nav a{color:white}section{background:white;padding:2vw;border-radius:14px;margin:20px 0}.wrap{overflow:auto}table{width:100%;text-align:left;border-collapse:collapse;white-space:nowrap;font-variant-numeric:tabular-nums}td,th{padding:9px 11px;border-bottom:1px solid #dee8ee}th,pre{background:#edf4f6}tr:hover{background:#f6fafc}details,section{scroll-margin-top:100px}summary{cursor:pointer;padding:9px 12px;font-weight:600}details{border-top:1px solid #e0e8ee}details[open]{padding-bottom:10px}details[open]>summary{background:#e6f0f2}details details{margin-left:1em}details p,details small{margin:10px 1em}pre{white-space:pre-wrap;overflow-wrap:anywhere;padding:12px;margin:6px 1em}.PASS{color:#117257}.FAIL{color:#b23d27}.ERROR,.REVIEW{color:#965906}h4{padding:6px 12px;background:#1b4357;color:white}h4 span{color:white!important}"""


def export(db, ids, dest):
    dest.mkdir(parents=True, exist_ok=True)
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    text = f'<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Main 双端实测</title><style>{CSS}</style><body><small>AGENTEVAL　/　JOBBENCH MAIN　 ·　{now} 本机快照</small><h1>双端交付与三套独立判定</h1>'
    text += "<p>每位 Judge 各自按原题权重评分，同组条件全部符合才计分。带 * 的区间表示仍有未决项，若同组已明确失分，区间两端可能相同。首轮与补跑分开保留。没有跨 Judge 的合并成绩。</p><p>评审范围为最终答复和交付正文。工作簿保留工作表、单元格、公式及可用的缓存值，未重算。文档按文字评审，版式、图表、外链、修订标记等仍需另验。土木、GPU 和关账题两端均附固定公开 PDF。此处为独立实验结果，不覆盖历史正式成绩。</p><nav>"
    text += (
        "".join(f'<a href="#{k}">{name}</a>' for k, name in triple.NAMES.items())
        + "</nav>"
    )
    for model in triple.MODELS:
        rows = collect(db, ids, model)
        triple.write(dest / (model + ".json"), rows)
        text += overview(rows, model)
    text += '<script>function jump(){let e=document.getElementById(location.hash.slice(1));if(e&&e.tagName==="DETAILS"){e.open=true;e.scrollIntoView()}}window.onhashchange=jump;jump()</script></body></html>'
    path = dest / "index.html"
    tmp = dest / "report.tmp"
    tmp.write_text(text, "utf8")
    tmp.replace(path)
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("experiments", nargs="+")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    print(export(Store(), args.experiments, args.out))
