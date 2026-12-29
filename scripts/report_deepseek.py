"""Build a local comparison using the original prompts. Never send API requests."""

import argparse
import json
from pathlib import Path
from html import escape
from agenteval import diagnostics as d, full_pairs as f, full_results as fr


def table(headers, rows):
    def tr(tag, values):
        return (
            "<tr>"
            + "".join(f"<{tag}>{escape(str(v))}</{tag}>" for v in values)
            + "</tr>"
        )

    return (
        '<div class="wide"><table>'
        + tr("th", headers)
        + "".join(tr("td", r) for r in rows)
        + "</table></div>"
    )


def stats(cases, rows):
    c = d.summarize(cases, rows)
    return [
        f"{c[n]}/{c[m]}" if c[m] else "—"
        for n, m in [
            ("correct", "valid"),
            ("both", "pairs"),
            ("false_pass", "negative"),
            ("false_fail", "positive"),
            ("covered", "eligible"),
        ]
    ] + [c["review"], c["error"]]


def render(dst, review):
    old = d.samples()
    frozen = f.frozen()
    answers = d.load(review)
    labels = fr.labels_for(answers, frozen)
    full, excluded = fr.select(frozen, labels)
    f.require(not excluded and len(full) == 30, "需要完整最终标签")
    f.require(
        all(old[k]["expected"] == labels["V" + k] for k in old), "两套材料标签不一致"
    )
    original = fr.deepseek_fragments()
    latest = fr.verify(frozen, "deepseek")
    records = [original, latest]
    for rec in records:
        f.require(rec["state"] == "finished" and len(rec["rows"]) == 30, "试跑尚未完成")
    names = {
        "deepseek": "DeepSeek V4 Pro",
        "kimi": "Kimi K3.1 Pro",
        "qwen": "Qwen Plus",
    }
    history = {"deepseek": original["rows"]}
    current = {"deepseek": latest["rows"]}
    for m in f.PROVIDERS:
        current[m] = fr.verify(frozen, m)["rows"]
        history[m] = {k: v for sp in d.SPLITS for k, v in d.history(m, sp)["A"].items()}
    corpora = [("改前 · 合成片段", old, history), ("改后 · 完整交付", full, current)]
    groups = []
    summary = []
    report = dict(labels=d.fingerprint(answers), version="A", models=names, sets={})
    for title, cases, judges in corpora:
        for m in names:
            summary.append([names[m], title, *stats(cases, judges[m])])
        rows = judges["deepseek"]
        for dim in dict.fromkeys(x["dimension"] for x in cases.values()):
            sub = {k: s for k, s in cases.items() if s["dimension"] == dim}
            groups.append([title, dim, *stats(sub, rows)])
        rec = original if cases is old else latest
        report["sets"][title] = dict(
            stamp=rec["stamp"],
            metrics={m: d.summarize(cases, t) for m, t in judges.items()},
            cases=cases,
            deepseek=rows,
            history=rec["history"],
            comparison={
                k: {m: t[k]["decision"] for m, t in judges.items()} for k in cases
            },
        )
    valid = {
        k: s
        for k, s in full.items()
        if all(
            t["V" + n]["decision"] in d.DECISIONS
            for t in current.values()
            for n in d.PAIRS[s["pair_id"]]
        )
    }
    columns = [
        "单项相符",
        "整对正确",
        "误放 / 反例",
        "误拒 / 正例",
        "预设行覆盖",
        "未决",
        "异常",
    ]
    html = """<!doctype html><html lang="zh-CN"><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>DeepSeek · 改前改后 60 条判定</title><style>
    body{max-width:1090px;margin:auto;padding:32px 4%;font:16px/1.72 'Microsoft YaHei',sans-serif;background:#f4f7f7;color:#163443}h1,h2{line-height:1.35}h2{margin-top:32px}small{color:#566d76}
    table{border-collapse:collapse;width:100%;white-space:nowrap;background:white;font-size:15px}td,th{padding:9px;text-align:right;border-bottom:1px solid #dae6e5}td:first-child,th:first-child{text-align:left}th{background:#153d50;color:white}.wide{overflow:auto}summary,b{color:#096453;font-weight:bold}summary{cursor:pointer}
    details{border:1px solid #d7e4e4;border-radius:12px;background:white;padding:16px 20px;margin:12px 0;overflow-wrap:anywhere}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f1f5f6;padding:10px}button{border:1px solid #b3c9ca;cursor:pointer;font:inherit;border-radius:8px;background:white;color:#194b50;padding:6px 14px;margin-right:6px}button.on{background:#10695f;color:white}.err{color:#af4a21}article{border-top:1px solid #deebec;margin-top:12px}
    </style><small>AGENTEVAL　/　JUDGE 诊断　·　原版 A</small>
    <h1>DeepSeek 能识别哪些关键差异？</h1>
    <p>同样的 15 条评分条件，每条各有正反两份材料。旧片段用原预设，完整交付用 28 条人工盲评加 2 条助手补评。完整交付保留归档的最终消息与附件全文，正反版本之间只有一行差异。每个样本独立请求一次，协议重试单列。Kimi 和 Qwen 读取已归档的 A 版结果。</p>"""
    html += table(["Judge", "材料", *columns], summary)
    html += "<p>误放表示反例被通过，误拒表示正例被拒绝。异常不计为语义错误，未完成的配对不进入整对分母。两张长表的正例没有设置核查行，引用覆盖仅供定位。</p><h2>三者均完成的完整交付对</h2>"
    html += table(
        ["Judge", *columns], [[names[m], *stats(valid, current[m])] for m in names]
    )
    html += (
        "<p>共同有效范围会排除未完成的配对，需结合各自全部结果解读。样本是人为编辑的真实交付变体，单轮结果不代表自然交付的准确率或跨轮稳定性。</p><h2>DeepSeek 五维度</h2>"
        + table(["材料", "维度", *columns], groups)
    )
    html += "<h2>调用记录</h2>" + table(
        ["材料", "初判", "重试", "记录的总 Token", "返回模型"],
        [
            [
                title,
                len(judges["deepseek"]),
                d.summarize(cases, judges["deepseek"])["retries"],
                f"{sum(r.get('usage', {}).get('total_tokens', 0) for r in judges['deepseek'].values()):,}",
                ", ".join(
                    sorted(
                        {
                            r["response_model"]
                            for r in judges["deepseek"].values()
                            if "response_model" in r
                        }
                    )
                ),
            ]
            for title, cases, judges in corpora
        ],
    )
    html += "<p>使用官方 API，思考强度 high。Token 仅合计返回用量的记录。只传入原题、组说明、单项条件和匿名正文。未改写正式成绩。</p><h2>逐对核查</h2><p>每格按正例、反例顺序排列。展开即可查看 DeepSeek 对四份材料的判断、引文与完整输入。</p>"
    html += """<button class=on onclick="filter(this,0)">全部条件</button><button onclick="filter(this,1)">DeepSeek 有偏差或未决</button>"""
    z = {"PASS": "通过", "FAIL": "拒绝", "ERROR": "异常", "REVIEW": "未决"}
    for pid, pair in d.PAIRS.items():
        a = full["V" + pair[0]]
        subgroups = []
        issue = False
        notes = []
        for title, cases, judges in corpora:
            keys = [k if cases is old else "V" + k for k in pair]
            subgroups.append(
                [
                    title,
                    *[
                        " / ".join(z[judges[m][k]["decision"]] for k in keys)
                        for m in names
                    ],
                ]
            )
            for k in keys:
                s = cases[k]
                row = judges["deepseek"][k]
                bad = row["decision"] != s["expected"]
                issue |= bad
                notes.append(
                    f'<article><h3>{title}　{k}　应{z[s["expected"]]}　<b class="{"err" if bad else ""}">实际{z[row["decision"]]}</b></h3><p>{escape(row["reason"])}</p>'
                )
                for q in row.get("evidence", []):
                    notes.append(
                        f"<small>{escape(q['file'])}　L{q['line_start']}</small><pre>{escape(q['quote'])}</pre>"
                    )
                p = s["request"]
                notes.append(
                    "<details><summary>核对条件、评分口径和交付全文</summary><p>"
                    + escape(s["rule"])
                    + "</p><pre>"
                    + escape(
                        p["task"]["prompt"]
                        + "\n"
                        + p["group"]["question"]
                        + "\n"
                        + p["item"]["text"]
                    )
                    + "</pre>"
                )
                for name, text in p["docs"].items():
                    notes.append(
                        "<b>"
                        + escape(name)
                        + "</b><pre>"
                        + escape(
                            "\n".join(
                                f"{j} | {line}"
                                for j, line in enumerate(text.splitlines(), 1)
                            )
                        )
                        + "</pre>"
                    )
                notes.append("</details></article>")
        html += f'<details class="pair" data-issue="{int(issue)}"><summary>{pid}　{escape(a["name"])}　·　{a["dimension"]}　{"有偏差或未决" if issue else "四条均相符"}</summary>'
        html += (
            table(["材料", *names.values()], subgroups) + "".join(notes) + "</details>"
        )
    html += """<script>function filter(btn,val){document.querySelectorAll('button').forEach(x=>x.classList.toggle('on',x===btn));document.querySelectorAll('.pair').forEach(el=>el.hidden=val===1&&el.dataset.issue==='0')}</script></html>"""
    dst.mkdir(parents=True, exist_ok=True)
    (dst / "DeepSeek-改前改后60条判定.html").write_text(html, "utf8")
    (dst / "DeepSeek-改前改后60条判定.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=1), "utf8"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--review", required=True, type=Path)
    args = parser.parse_args()
    render(args.output, args.review)
