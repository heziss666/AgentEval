"""Read-only Main 05/06 + A/N/W follow-up. Keep each judge independent."""

import argparse
from collections import Counter
from copy import deepcopy
import csv
import hashlib
import json
from os.path import commonprefix
from pathlib import Path

from agenteval import cli_judge, meter, scoring, triple
from agenteval.store import Store
from scripts import qwen_supplement as supplement, report_three as report

TASKS = "CHPALNEW"
ADDED = {"Ad", "Nd", "Wd"}
ORDER = [k + a for k in TASKS for a in "cd"]
V2 = triple.line_api.TRIPLE_PROTOCOL


def code(row):
    return row["task"] + {"codex": "c", "dsh": "d"}[row["agent"]]


def index(records, expected):
    result = {}
    for row in records:
        if row["state"] != "succeeded":
            continue
        key = code(row)
        if key in result:
            raise ValueError(f"重复交付 {key}")
        result[key] = row
    if set(result) != set(expected):
        raise ValueError("缺失或多余的交付 " + str(sorted(set(result) ^ set(expected))))
    return result


def resolve(record, model, task, extra):
    """Produce a derived view. Retain the original errors and their provenance."""
    row = deepcopy(record)
    key = code(row)
    changes = supplement.EXPECTED.get(key, []) if model == "qwen" else []
    invalid = {k for k, v in row["rows"].items() if v["decision"] == "ERROR"}
    if set(changes) != invalid:
        raise ValueError(f"异常项与补评不一致 {key} {model}")
    row["overrides"] = {}
    for k in changes:
        if extra["rows"][k]["decision"] not in ("PASS", "FAIL"):
            raise ValueError(f"补评未决 {k}")
        row["overrides"][k] = dict(original=row["rows"][k], config=extra["config"])
        row["rows"][k] = deepcopy(extra["rows"][k])
    ds = {k: v["decision"] for k, v in row["rows"].items()}
    if set(ds) != set(scoring.criteria(task)) or set(ds.values()) - {"PASS", "FAIL"}:
        raise ValueError(f"存在缺项或待核对判定 {key} {model}")
    row["summary"] = scoring.summary(task, ds)
    row["warning_ids"] = [k for k, v in row["rows"].items() if v.get("citation_issues")]
    return row


def stats(rows, agent):
    records = [r for r in rows if r["agent"] == agent]
    return dict(
        mean=scoring.mean([r["summary"]["score"] for r in records]),
        passed=sum(r["summary"]["passed"] for r in records),
        total=sum(r["summary"]["n"] for r in records),
        warnings=sum(len(r["warning_ids"]) for r in records),
    )


def prefix_check(task, docs, rows):
    """Verify actual user-message hashes and compare layouts without API calls."""
    bodies = [[], []]
    systems = set()
    for group in task["groups"]:
        for item in group["items"]:
            for version in (0, 1):
                payload = cli_judge.line_payload(
                    task, group, item, docs, indexed=True, files_first=bool(version)
                )
                bodies[version].append(json.dumps(payload, ensure_ascii=False))
            expected = hashlib.sha256(bodies[1][-1].encode()).hexdigest()
            hashes = rows[item["id"]]["request_hashes"]
            if not hashes or any(v["user"] != expected for v in hashes):
                raise ValueError("实际请求与完整交付正文不符")
            systems.update(v["system"] for v in hashes)
    if len(systems) != 1:
        raise ValueError("同一交付的系统指令发生变化")
    return dict(
        system_sha256=systems.pop(),
        verified=len(bodies[1]),
        v1_common_chars=len(commonprefix(bodies[0])),
        v2_common_chars=len(commonprefix(bodies[1])),
        mean_chars=round(sum(map(len, bodies[1])) / len(bodies[1])),
    )


def verify(db, records, seen):
    usage = []
    prompts = {}
    for key in sorted(ADDED):
        r = records[key]
        folder = triple.folder(db, r["experiment"]) / r["id"]
        if r["config"].get("triple_protocol") != V2:
            raise ValueError("补跑协议不一致")
        docs = triple.read(folder / "manifest.json")["docs"]
        prompts[key] = prefix_check(db.task(r["id"]), docs, r["rows"])
        for k, row in r["rows"].items():
            if not row.get("response_ids"):
                raise ValueError("补跑缺少响应归档")
            supplement.checked(row, k, docs, r["config"])
        usage.extend(dict(task=key, **v) for v in meter.ledger(r, docs, seen))
    return usage, prompts


def combine(db, source, followup):
    _, jobs, extra = supplement.evaluate(source)
    if extra.get("current") or set(extra["rows"]) != set(jobs):
        raise ValueError("原 13 项补评未完成")
    seen = {i for v in extra["rows"].values() for i in v["response_ids"]}
    result, audit, baseline = {}, {}, None
    for model in triple.MODELS:
        old = triple.read(source / (model + ".json"))
        ids = list(dict.fromkeys(r["experiment"] for r in old))
        if report.collect(db, ids, model) != old:
            raise ValueError(f"原始快照与本机存档不符 {model}")
        records = index(old, set(ORDER) - ADDED)
        current = report.collect(db, [followup], model)
        records.update(index(current, ADDED))
        for key in ADDED:
            p = triple.folder(db, followup) / records[key]["id"] / (model + ".json")
            if triple.read(p).get("current"):
                raise ValueError("仍有正在执行的判定")
        for k in TASKS:
            left, right = (records[k + a]["id"] for a in "cd")
            if db.task(left) != db.task(right):
                raise ValueError(f"双方题目或评分标准不一致 {k}")
        signature = [(records[k]["id"], records[k]["document_hash"]) for k in ORDER]
        if baseline is not None and signature != baseline:
            raise ValueError("三位评委使用的交付不同")
        baseline = signature
        usage, prompts = verify(db, records, seen)
        rows = [
            resolve(records[k], model, db.task(records[k]["id"]), extra) for k in ORDER
        ]
        result[model] = rows
        totals = {a: stats(rows, a) for a in ("codex", "dsh")}
        if any(x["total"] != 255 for x in totals.values()):
            raise ValueError("条件总数不符")
        old_counts = Counter(r["state"] for r in old if r["state"] != "succeeded")
        audit[model] = dict(
            totals=totals,
            usage=usage,
            prompts=prompts,
            prior_unsuccessful=dict(old_counts),
        )
    return result, audit


def label(r):
    if code(r) in ADDED:
        return "补跑 · v2"
    base = "补跑" if r["attempt"] > 1 else "首轮"
    return f"{base} · v1" + (
        f"（{len(r['overrides'])} 项 v2 补评）" if r["overrides"] else ""
    )


def cell(row, model):
    s = row["summary"]
    return (
        f'<td><a href="#d{model}{row["id"]}"><b>{s["score"]:.2f}</b></a></td>'
        f"<td>{s['passed']}/{s['n']}</td><td>{len(row['warning_ids'])}</td>"
    )


def table(model, rows, data):
    stats_c, stats_d = data["totals"].values()
    html = (
        f'<section id="{model}"><h2>{triple.NAMES[model]}</h2><div class="wrap"><table>'
        '<thead><tr><th rowspan="2">Main 原题</th><th colspan="3">Codex</th><th colspan="3">DSH</th>'
        '<th rowspan="2">分差<br>Codex − DSH</th></tr><tr>'
        + "<th>得分</th><th>符合项</th><th>引用告警</th>" * 2
        + "</tr></thead><tbody>"
    )
    for c, d in zip(rows[::2], rows[1::2], strict=True):
        mark = " <small>补跑 DSH</small>" if code(d) in ADDED else ""
        delta = c["summary"]["score"] - d["summary"]["score"]
        html += (
            f"<tr><td>{c['task']}　{report.h(c['title'])}{mark}</td>"
            f"{cell(c, model)}{cell(d, model)}<td>{delta:+.2f}</td></tr>"
        )
    html += "<tr><th>八题均分 / 项数合计</th>"
    for s in [stats_c, stats_d]:
        html += f"<th>{s['mean']:.2f}</th><th>{s['passed']}/{s['total']}</th><th>{s['warnings']}</th>"
    html += (
        f"<th>{stats_c['mean'] - stats_d['mean']:+.2f}</th></tr></tbody></table></div>"
    )
    usage = data["usage"]
    measured = [v for v in usage if v["cache_read"] is not None]
    total = sum(v["prompt"] for v in measured)
    hit = sum(v["cache_read"] for v in measured)
    ratio = f"{hit:,} / {total:,}（{hit / total:.1%}）" if total else "未提供"
    html += (
        f"<p>新增 85 项共发起 {len(usage)} 次请求，{len(measured)} 次报告缓存用量。"
        f"命中输入 token 占比为 {ratio}。"
        f"用量不完整的请求有 {sum(not v['known'] for v in usage)} 次。</p>"
        f'<p><a href="{model}.json">下载逐项记录</a>　<a href="#top">返回总览</a></p>'
    )
    warnings = [
        f'<li><a href="#i{model}{r["id"]}-{k}">{r["agent"].upper()} · {k}　'
        f"{report.h(r['criteria'][k]['zh'])}</a>　"
        f"{report.h('、'.join(r['rows'][k]['citation_issues']))}</li>"
        for r in rows
        for k in r["warning_ids"]
    ]
    if warnings:
        html += (
            f"<details><summary>查看 {len(warnings)} 条引用告警</summary><ol>"
            + "".join(warnings)
            + "</ol></details>"
        )
    html += "<h3>逐项判定与证据</h3>"
    for row in rows:
        html += report.detail(row, model, round_label=label(row))
    return html + "</section>"


def render(result, audit):
    changes = Counter()
    for r in result["deepseek"]:
        if code(r) == "Wd":
            for attachment in r["attachments"].values():
                changes.update(attachment.get("tracked_text", {}))
    edits = (
        f"DSH 的 W 题另附 Word 修订记录，包含 {changes['deleted']} 处删除、"
        f"{changes['inserted']} 处文字插入和 {changes['inserted-row']} 个新增表格行。"
        if changes
        else ""
    )
    prefix_rows = "".join(
        f"<tr><td>{k[0]}</td><td>{v['verified']}</td><td>{v['mean_chars']:,}</td>"
        f"<td>{v['v1_common_chars']:,}</td><td>{v['v2_common_chars']:,}</td></tr>"
        for k, v in audit["deepseek"]["prompts"].items()
    )
    nav = "".join(f'<a href="#{k}">{name}</a>' for k, name in triple.NAMES.items())
    html = f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Main 八题 · Codex 与 DSH 逐题对照</title>
<style>{report.CSS}
th,td{{text-align:right}}th:first-child,td:first-child{{text-align:left}}
td b{{font-size:17px;text-decoration:underline;text-underline-offset:4px}}
thead tr:first-child th[colspan]{{text-align:center;background:#dfeef0}}
section>p{{color:#405465}}h3{{margin-top:30px}}
@media(max-width:600px){{nav{{gap:10px;font-size:12px;padding:12px 8px}}}}
</style><body id="top"><small>AGENTEVAL　/　JOBBENCH MAIN　 ·　05 / 06 / 07</small>
<h1>八道原题，双端交付对照</h1>
<p>每位评委独立判定 16 份交付的 510 个条件。点击分数可查看题面、文件清单、每条理由和证据。每组条件全通过才得该组权重，八题均分按题等权计算。引用告警按涉及的条件数统计，对应行号须复查。</p>
<nav>{nav}</nav>
<section><h2>本次范围</h2>
<p>沿用原 13 份交付，新增 DSH 的 A、N、W 三份。两端题面、输入和评分标准逐题核对相同。只计成功交付，早先 7 次失败或取消记录保留在原报告。这里的成绩反映成功交付质量，无法直接衡量首轮完成率。</p>
<p>旧版 v1 共 425 项。千问原有 13 项异常，沿用单独完成的新版补评。新增的 85 项全部按 v2 判定。v2 将完整交付文本前置，要求核对整组记录，保留有明确结论但行号异常的实验判定。协议混用会影响比较，尤其是 A、N、W 的双端分差。</p>
<p>评审材料包括最终回复和交付正文。工作簿保留单元格、公式及可用的缓存值，未重算。{edits}图表、版式、修订显示效果和外链等不能靠正文完全验证。结果独立于正式成绩和原盲评快照。</p>
<details><summary>检查新版请求结构</summary>
<p>把相同交付按两种顺序在本机重建。旧版先放逐项变化的评分条件，新版先放题面和交付，再给一项标准。已逐条比对三位评委的新版请求摘要，未为比较重发旧版。下表统计用户消息的字符数，各家实际缓存命中量见分数表下方。</p>
<div class="wrap"><table><tr><th>题号</th><th>每位评委项数</th><th>平均长度</th><th>旧版共同前缀</th><th>新版共同前缀</th></tr>{prefix_rows}</table></div></details>
<p><a href="scores.csv">导出分数与逐题统计</a>　<a href="audit.json">核查新增调用及用量</a></p></section>"""
    html += "".join(table(k, result[k], audit[k]) for k in triple.MODELS)
    return (
        html
        + """<script>function jump(){let e=document.getElementById(location.hash.slice(1));
if(e&&e.tagName==="DETAILS"){let node=e;while(node){node.open=true;node=node.parentElement.closest("details")}e.scrollIntoView()}}
window.onhashchange=jump;document.querySelectorAll('a[href^="#"]').forEach(a=>a.onclick=()=>setTimeout(jump,0));jump()
</script></body></html>"""
    )


def export(db, source, followup, dest):
    if dest.resolve() == source.resolve():
        raise ValueError("请使用独立导出目录")
    result, audit = combine(db, source, followup)
    html = render(result, audit)
    dest.mkdir(exist_ok=True, parents=True)
    triple.write(dest / "audit.json", audit)
    with (dest / "scores.csv").open("w", encoding="utf-8-sig", newline="") as f:
        csv_out = csv.writer(f)
        csv_out.writerow(
            [
                "评委",
                "题号",
                "题名",
                "Agent",
                "轮次与协议",
                "得分",
                "符合项",
                "总项",
                "引用告警数",
                "运行编号",
            ]
        )
        for model, records in result.items():
            triple.write(dest / (model + ".json"), records)
            for r in records:
                s = r["summary"]
                csv_out.writerow(
                    [
                        triple.NAMES[model],
                        r["task"],
                        r["title"],
                        r["agent"],
                        label(r),
                        s["score"],
                        s["passed"],
                        s["n"],
                        len(r["warning_ids"]),
                        r["id"],
                    ]
                )
    path = dest / "index.html"
    path.write_text(html, "utf8")
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("followup")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    print(export(Store(), args.source, args.followup, args.out))
