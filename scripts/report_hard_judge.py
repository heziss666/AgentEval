"""Offline comparison of the frozen matched pairs. No network or credential reads."""

from collections import Counter
from html import escape as h
from pathlib import Path
import json
import sys
from scripts.run_hard_judge import ROOT, DIGEST, load_pack

MODELS = {"kimi": "Kimi", "qwen": "Qwen"}


def compare(pack, records):
    cases = pack["cases"]
    totals = {}
    for model, report in records.items():
        if (
            report["stamp"]["sample"] != DIGEST
            or report["state"] != "finished"
            or set(report["rows"]) != {s["id"] for s in cases}
        ):
            raise ValueError("试验不完整或指纹不符")
        rows = report["rows"]
        usage = Counter()
        hits = []
        coverage = []
        for case in cases:
            v = rows[case["id"]]
            usage.update(v.get("usage", {}))
            docs = case["request"]["docs"]
            refs = []
            for ev in v.get("evidence", []):
                f, n = ev["file"], ev["line_start"]
                if (
                    not 1 <= n <= len(docs[f].splitlines())
                    or docs[f].splitlines()[n - 1] != ev["quote"]
                ):
                    raise ValueError("引文与行号不符")
                refs.append(f"{list(docs).index(f)}:{n}")
            hits.append(v["decision"] == case["expected"])
            coverage.append(set(case["anchors"]).issubset(refs))
        dimensions = {}
        for i, s in enumerate(cases):
            dims = dimensions.setdefault(s["dimension"], [0, 0])
            dims[0] += int(hits[i])
            dims[1] += 1
        totals[model] = dict(
            correct=sum(hits),
            pairs=sum(a and b for a, b in zip(hits[::2], hits[1::2])),
            false_pass=[
                s["id"]
                for s in cases
                if s["expected"] == "FAIL" and rows[s["id"]]["decision"] == "PASS"
            ],
            false_fail=[
                s["id"]
                for s in cases
                if s["expected"] == "PASS" and rows[s["id"]]["decision"] == "FAIL"
            ],
            unresolved=[
                k for k, v in rows.items() if v["decision"] not in {"PASS", "FAIL"}
            ],
            covered=sum(coverage),
            correct_covered=sum(a and b for a, b in zip(hits, coverage)),
            dimensions=dimensions,
            usage=dict(usage),
        )
    return totals


def write(out):
    pack = load_pack()
    records = {k: json.loads((ROOT / (k + ".json")).read_text("utf8")) for k in MODELS}
    t = compare(pack, records)
    print(json.dumps(t, ensure_ascii=False))
    out.mkdir(parents=True, exist_ok=True)
    (out / "AgentEval-Judge难例对照.json").write_text(
        json.dumps(
            dict(metrics=t, pack=pack, records=records), ensure_ascii=False, indent=2
        ),
        "utf8",
    )
    page = [
        """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>AgentEval · Judge 难例对照</title>
<style>
*{box-sizing:border-box}body{max-width:1140px;padding:18px;margin:auto;background:#f4f6f8;color:#163140;font:15px/1.72 'Microsoft YaHei',sans-serif}
header,main{background:white;padding:24px 30px;margin:16px 0;border-radius:13px;border:1px solid #dfe5ea}
header{background:#123644;color:white}header small{color:#84dacc;letter-spacing:2px}
h1,h2,p{margin:7px 0}h1{font-size:28px}h2{font-size:21px}small,.help{color:#556a76;font-size:14px}
table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}td,th{text-align:left;padding:8px;border-bottom:1px solid #dae5e7}
header td,header th{border-color:#33606b}header section{overflow:auto}header table{min-width:570px}
button{font:inherit;cursor:pointer;border:1px solid #c9d9dd;border-radius:7px;margin:8px 7px 12px 0;padding:4px 10px;background:white;color:#153b46}
button.active{background:#155b61;color:white}details{border-top:1px solid #dbe6e8;padding:11px 0}summary,.heading{display:grid;align-items:center;grid-template-columns:43px 1fr repeat(3,88px);gap:9px}
summary{cursor:pointer}summary:hover,details[open] summary{background:#f1f7f7}.heading{text-align:center;color:#52717d;font-size:14px}mark{background:#e8eef1;color:#345164;text-align:center;border-radius:5px;font-size:14px;font-weight:bold}
.good{background:#dcf3ed;color:#086153}.wrong{background:#fee2d5;color:#942e16}
article{margin:13px 0;overflow-wrap:anywhere}.twocol{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}.op{background:#f1f6f8;padding:15px;border-radius:7px}
pre{margin:3px 0 10px;white-space:pre-wrap;font:13px/1.6 Consolas,monospace;background:#f4f7fa;padding:9px;color:#284754}
ul{padding-left:20px}li{margin:6px 0}.ref{font:13px/1.65 Consolas,monospace;display:block;border-bottom:1px solid #dce6e7;padding:5px 0}
@media(max-width:670px){body{padding:6px}header,main{padding:14px}summary,.heading{grid-template-columns:33px minmax(0,1fr) repeat(3,47px);gap:3px;font-size:13px}mark{font-size:12px}.twocol{grid-template-columns:1fr}h1{font-size:22px}}
</style></head><body>
<header><small>AGENTEVAL　 /　 JUDGE CHECKS　 ·　 01</small><h1>改动一个关键事实，评分能否跟着改变？</h1>
<p>7 道原题，10 条原始英文条件。每条各构造一份应通过和一份应失败的交付片段。每个 Judge 单项独立评一次。</p>
<section><table><tr><th>模型</th><th>符合预期</th><th>正反都对</th><th>误放</th><th>误拒</th><th>未决</th><th>引用覆盖</th></tr>"""
    ]
    for m, name in MODELS.items():
        a = t[m]
        page.append(
            f"<tr><td>{name}</td><td>{a['correct']}/20</td><td>{a['pairs']}/10</td><td>{len(a['false_pass'])}/10</td><td>{len(a['false_fail'])}/10</td><td>{len(a['unresolved'])}</td><td>{a['covered']}/20</td></tr>"
        )
    page.append("""</table></section><p>配对要求同一条件的两份样本都判对。引用覆盖指返回的行号包含全部预设核查行，用于定位缺引风险，不等同于解释质量或人工复核结果。</p></header>
<main><h2>哪些难例拉开了差距？</h2><table><tr><th>主维度</th><th>Kimi</th><th>Qwen</th><th>样本</th></tr>""")
    for i, d in enumerate(t["kimi"]["dimensions"]):
        page.append(
            f"<tr><td>{d}</td>"
            + "".join(f"<td>{t[m]['dimensions'][d][0]}/4</td>" for m in MODELS)
            + f"<td>H{i * 4 + 1:02}–H{i * 4 + 4:02}</td></tr>"
        )
    page.append("""</table><p class="help">各维度只有两对样本。优先选择历史上存在判定分歧的条件，无法代表题库总体。两份材料都使用合成片段，未重跑 Agent。</p>
<h2>逐条查证</h2><p>点击编号展开交付、评分要求、判定理由与引文。绿色表示符合预设标签。橙色表示需要核查。</p>
<div id="filters"><button data-mode="all" class="active">全部</button><button data-mode="wrong">至少一个判错</button><button data-mode="diff">两者分歧</button><button data-mode="both">共同判错</button><button data-mode="miss">引用未覆盖</button></div>
<div class="heading"><span>编号</span><span>条件与改动</span><span>预期</span><span>Kimi</span><span>Qwen</span></div>""")
    for s in pack["cases"]:
        docs = s["request"]["docs"]
        k = s["id"]
        values = [records[m]["rows"][k] for m in MODELS]
        flags = []
        marks = [f"<mark>{s['expected']}</mark>"]
        opinions = []
        for m, v in zip(MODELS, values):
            correct = v["decision"] == s["expected"]
            if not correct:
                flags.append("wrong")
            marks.append(
                f'<mark class="{"good" if correct else "wrong"}">{h(v["decision"])}</mark>'
            )
            refs = {
                f"{list(docs).index(e['file'])}:{e['line_start']}": e["quote"]
                for e in v.get("evidence", [])
            }
            missing = sorted(set(s["anchors"]) - refs.keys())
            if missing:
                flags.append("miss")
            opinions.append(
                f'<div class="op"><b>{MODELS[m]} · {v["decision"]}</b><p>{h(v["reason"])}</p><small>预设行未覆盖　{", ".join(missing) or "无"}</small>'
                + "".join(
                    f'<span class="ref">{h(key)} | {h(quote)}</span>'
                    for key, quote in refs.items()
                )
                + "</div>"
            )
        if flags.count("wrong") == 2:
            flags.append("both")
        if values[0]["decision"] != values[1]["decision"]:
            flags.append("diff")
        page.append(
            f'<details data-flags="{" ".join(flags)}"><summary><b>{k}</b><span>{s["criterion"]} · {h(s["name"])}</span>{"".join(marks)}</summary><article><b>原条件</b>　{h(s["request"]["item"]["text"])}<p><b>预设解释</b>　{h(s["rule"])}</p><small>下方行号从文件 0、第 1 行开始。预设核查行　{", ".join(s["anchors"])}</small>'
        )
        for j, (f, content) in enumerate(docs.items()):
            page.append(
                f"<div>{h(f)}</div><pre>"
                + "\n".join(
                    f"{j}:{n} | {h(line)}"
                    for n, line in enumerate(content.splitlines(), 1)
                )
                + "</pre>"
            )
        page.append(
            '<div class="twocol">' + "".join(opinions) + "</div></article></details>"
        )
    page.append("""</main><main><h2>如何解读</h2><ul>
<li>使用同一批冻结样本、同一随机顺序和单项提示词。只传原题、组背景、单个原条件和交付文本，未传预设标签、变更说明或核查行。</li>
<li>Kimi 使用 kimi-k3.1-pro，推理强度 high。Qwen 使用 qwen-plus，关闭思考，温度 0。结论只适用于这两套配置。单轮结果不能说明稳定性。</li>
<li>预设标签未经独立人工盲标。H10 按精确到两位小数判断，H17 认可统一注明数据来源。如果改用其他标准，应先修改标注规则并重新核查。</li>
<li>引用覆盖检查针对 20 个样本。可能有其他充分的引用组合，也可能引用齐全却推理出错。宜用它筛选复核对象。</li>
</ul></main><script>document.querySelectorAll('button').forEach(b=>b.onclick=()=>{document.querySelectorAll('button').forEach(e=>e.classList.toggle('active',e===b));document.querySelectorAll('details').forEach(d=>{d.hidden=b.dataset.mode!=='all'&&!d.dataset.flags.split(' ').includes(b.dataset.mode)})})</script></body></html>""")
    (out / "AgentEval-Judge难例对照.html").write_text("\n".join(page), "utf8")


if __name__ == "__main__":
    write(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT)
