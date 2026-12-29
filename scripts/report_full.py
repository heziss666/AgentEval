"""Render a local, answer-bearing report on frozen full deliveries. No network."""

import argparse
import json
from pathlib import Path
from html import escape
from collections import Counter
from agenteval import full_pairs as f, diagnostics as d, full_results as r


def table(headers, rows):
    def tr(tag, items):
        return (
            "<tr>"
            + "".join(f"<{tag}>{escape(str(v))}</{tag}>" for v in items)
            + "</tr>"
        )

    return (
        '<div class="scroll"><table>'
        + tr("th", headers)
        + "".join(tr("td", row) for row in rows)
        + "</table></div>"
    )


def frac(n, m):
    return f"{n}/{m}" if m else "—"


def metrics(name, c):
    return [
        name,
        frac(c["correct"], c["valid"]),
        frac(c["both"], c["pairs"]),
        frac(c["false_fail"], c["positive"]),
        frac(c["false_pass"], c["negative"]),
        c["error"],
        frac(c["covered"], c["eligible"]),
    ]


def render(dst):
    cases = f.frozen()
    data = {m: r.verify(cases, m) for m in f.PROVIDERS}
    # Human observations below refer only to this fixed run.
    expected = {
        "kimi": "85c6539ee446bd7d089e1a8674b39648447a463b30ef57c54a94cecb14f284f8",
        "qwen": "e9621b23904e130bd81479557aa12f7f763136e7b6808f3ac3b1d1204a53eee4",
    }
    for model, rec in data.items():
        f.require(
            d.fingerprint(rec["rows"]) == expected[model],
            "批次已经变化，须重新审阅分析",
        )
        f.require(
            rec["state"] == "finished" and set(rec["rows"]) == set(cases),
            "仍有未运行项",
        )
    output = dict(corpus=f.HASH, labels="preset", cases=cases, models={})
    shared = {
        k: s
        for k, s in cases.items()
        if all(
            rec["rows"]["V" + a]["decision"] in d.DECISIONS
            for a in d.PAIRS[s["pair_id"]]
            for rec in data.values()
        )
    }
    headings = [
        "判定范围",
        "单项符合",
        "整对正确",
        "误拒 / 正例",
        "误放 / 反例",
        "异常",
        "核查行覆盖",
    ]
    summary, groups, compare, patterns, detail = [], [], [], [], []
    for model, rec in data.items():
        name = rec["stamp"]["config"]["model"]
        rows = rec["rows"]
        c = d.summarize(cases, rows)
        breakdown = r.breakdown(cases, rows)
        prior = {
            k: v for split in d.SPLITS for k, v in d.history(model, split)["A"].items()
        }
        old = d.summarize(d.samples(), prior)
        summary.append(metrics(name, c))
        compare.append(metrics(name + " · 旧片段", old))
        compare.append(metrics(name + " · 完整交付", c))
        summary.append(metrics(name + " · 共同完整对", d.summarize(shared, rows)))
        for group, v in breakdown.items():
            groups.append(metrics(d.MODELS[model] + " · " + group, v["metrics"]))
        pairs = Counter(
            tuple(rows["V" + k]["decision"] for k in keys) for keys in d.PAIRS.values()
        )
        stats = [
            pairs[t]
            for t in [
                ("PASS", "FAIL"),
                ("PASS", "PASS"),
                ("FAIL", "FAIL"),
                ("FAIL", "PASS"),
            ]
        ]
        patterns.append(
            [
                name,
                *stats,
                len(d.PAIRS) - sum(stats),
                c["retries"],
                sum(v.get("usage", {}).get("total_tokens", 0) for v in rows.values()),
            ]
        )
        output["models"][model] = dict(
            name=name,
            version="A",
            metrics=c,
            groups=breakdown,
            shared=d.summarize(shared, rows),
            rows=rows,
            old_metrics=old,
            history=rec["history"],
        )
    for pid, pair in d.PAIRS.items():
        a, b = [cases["V" + x] for x in pair]
        s = a["source"]
        detail.append(
            f"<details><summary>{escape(pid)}　{escape(a['name'])}　·　{escape(a['dimension'])}</summary>"
        )
        detail.append(
            f"<p>{escape(a['request']['item']['text'])}</p><p>预设口径　{escape(a['rule'])}</p>"
        )
        i, n = a["delta"]
        detail.append(
            f"<small>来源 {s['agent'].upper()}　·　{len(a['request']['docs'])} 份正文　·　差异在文件 {i} 第 {n} 行　·　两版各自相对原件改了 {len(a['modified'])} 和 {len(b['modified'])} 行</small>"
        )
        for sample in (a, b):
            key = sample["id"]
            detail.append(
                f"<h3>{key}　预设 {sample['expected']}</h3><pre>{escape(list(sample['request']['docs'].values())[i].splitlines()[n - 1])}</pre>"
            )
            for model, rec in data.items():
                row = rec["rows"][key]
                flag = d.inspect(sample, row)
                detail.append(
                    f"<p><b>{d.MODELS[model]}　{row['decision']}　{'、'.join(flag['flags'])}</b>　{escape(row.get('reason', ''))}</p>"
                )
                if row.get("evidence"):
                    detail.append("<details><summary>查阅引用原文</summary>")
                    for e in row["evidence"]:
                        detail.append(
                            f"<small>{escape(e['file'])}　L{e['line_start']}</small><pre>{escape(e['quote'])}</pre>"
                        )
                    detail.append("</details>")
        detail.append("</details>")
    html = (
        """<!doctype html><html lang=zh-CN><meta charset=utf-8><meta name=viewport content="width=device-width, initial-scale=1">
    <title>完整交付验证 · 预设标签</title><style>
    body{margin:0 auto;padding:30px 5%;max-width:1060px;font:16px/1.75 "Microsoft YaHei",sans-serif;color:#173445;background:#f7faf9}
    h1,h2,h3{line-height:1.4}h2{margin-top:36px}b,summary{color:#08685e}
    small{color:#536c7a}table{width:100%;white-space:nowrap;border-collapse:collapse;background:white;font-size:15px}th,td{padding:9px 13px;border-bottom:1px solid #dce6e4;text-align:right}td:first-child,th:first-child{text-align:left}th{background:#164454;color:white}summary{cursor:pointer;font-weight:bold}details{background:white;margin:10px 0;border:1px solid #dce6e4;padding:14px;border-radius:9px}
    pre{background:#f4f6f8;padding:12px;white-space:pre-wrap;overflow-wrap:anywhere}.scroll{overflow:auto}li{margin:10px 0}
    </style><small>AGENTEVAL　/　JUDGE 诊断　·　原版 A　·　含预设答案</small>
    <h1>完整交付中的关键差异，Judge 能发现多少？</h1>
    <p>本轮以 9 道题的 11 份真实交付为底稿，构造 15 对变体。每对只有一行不同，题面、组说明、评分条件及其他交付正文完全一致。按单条英文条件独立判定。<b>预设标签待盲评确认，结果不写入正式成绩。</b></p>
    <h2>每对都要两端判对</h2>"""
        + table(headings, summary)
        + """
    <p>共同完整对只保留两位 Judge 都有效返回的配对。Qwen 的 VN09 两次返回均未通过校验，仅记录 ValueError，无法进一步确定原因。该条不计入有效分母，VN10 仍计入单项。Qwen 配对分数为暂算。两位 Judge 均无 REVIEW。</p>
    <p>核查行覆盖表示引用包含全部预设核查行。两条需要检查整张长表的正例超过八行，不计覆盖率。所有实际引用都能定位回原文，但定位准确不能证明理由充分。</p>
    <h2>正反例各判成什么</h2>"""
        + table(
            [
                "模型",
                "正确区分",
                "都放行",
                "都拒绝",
                "方向颠倒",
                "未完成",
                "协议重试",
                "已记录 Token",
            ],
            patterns,
        )
        + """
    <p>Qwen 在 10 个完整对中给了两端相同的结论，宽松与严格各占一半。Kimi 在同一范围内区分了全部 14 对。Token 只合计有用量记录的判定，未含未返回用量的失败请求，不能用于核账。</p>
    <h2>五类条件及分批结果</h2>"""
        + table(headings, groups)
        + """
    <p>前五类各 3 对，后两组沿用原 20 条和后增 10 条的划分，两个角度不可相加。每类样本很少，维度只说明设计意图。</p>
    <h2>需人工确认的判定</h2><ul>
    <li><b>字段有占位文字是否算填了值</b>　Kimi 在 VN10 看到了事件邮编写着“未记录”，仍认定字段齐全。预设要求实际邮编。争议集中在“列存在”和“值存在”的区别。该对另一端 Qwen 异常，不能据此比较两者整对表现。</li>
    <li><b>理由和判定相反</b>　Qwen 对 VH03 的理由明确写出“该准则被满足”，结构化字段却为 FAIL。现有自动冲突检测只识别部分显式英文结论，未标出此例。保留原判，单列核查。</li>
    <li><b>逐行核实与跨行查找</b>　VH18 中 Qwen 用几行正确理由概括整张表，漏了仅写工单号和状态码的一行。VH05 中它要求出现完整日期字符串，忽略了表头写明月份、同一行给出日和更正编号。VH17 中使用其他接口的实测指标作比较是否充分，也值得确认。</li>
    <li><b>独立执行单项条件</b>　VH15 要求四类中至少解释三类，Qwen 认可三类仍因第四类未解释而拒绝。VN05 中它认可数值换算，另要求千分位和小数格式。VN08 则需区分组要求“至少一个示例”和单项要求“列出的例子准确”。</li>
    </ul>
    <h2>和旧片段分开比较</h2>"""
        + table(headings, compare)
        + """
    <p>Kimi 的偏差从旧 H12 转到 VN10。Qwen 旧片段和本轮各有 19 条符合，但本轮有一次异常。两套样本沿用相同的 15 条条件，关键事实的写法、背景与文件组织都有变化，不能把差异归因于文本长度。</p>
    <p>本轮每个模型使用一版提示词、一次独立评分，协议重试不算新一轮。只衡量这些变体上的区分能力，未验证跨轮稳定性，也无法推算九题所有自然交付的整体准确率。人工确认前保持原评分配置。</p>
    <h2>逐对核查</h2><p>展开查看改动行、判定理由和逐行引文。文件从 0 编号，行号从 1 开始。盲评编号不在本报告内。</p>"""
        + "".join(detail)
        + """
    <p><small>完整指最终消息与归档交付的全部可评分文本。保留提取出的表格及分页正文，不验证图片、排版、二进制原件或执行过程。请求逐条核对文件正文、内容摘要及证据位置。11 对基于 Codex，4 对基于 DSH，来源不均衡，不作 Agent 对比。</small></p></html>"""
    )
    dst.mkdir(exist_ok=True, parents=True)
    (dst / "验证报告-含答案.html").write_text(html, "utf8")
    (dst / "验证数据-含答案.json").write_text(
        json.dumps(output, ensure_ascii=False, indent=1), "utf8"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    render(parser.parse_args().output)
