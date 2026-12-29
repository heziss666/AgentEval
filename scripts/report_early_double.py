"""Read-only report. Run python -X utf8 -m scripts.report_early_double > report.md."""

from collections import Counter
from datetime import datetime, timedelta, timezone

from agenteval import judge_archive, meter, study, study_cases, triple
from scripts import early_double as run

BEIJING = timezone(timedelta(hours=8))
RATES = {"deepseek": (9, 0.3, 27), "kimi": (13, 1.3, 68), "qwen": (0.8, 0.16, 2)}


def tariff(model, created):
    local = datetime.fromisoformat(created).astimezone(BEIJING)
    if model == "deepseek" and (
        local.weekday() >= 5 or not (9 <= local.hour < 12 or 14 <= local.hour < 18)
    ):
        return tuple(n / 2 for n in RATES[model])
    return RATES[model]


def account(model, record, case, cfg, seen):
    req = case["request"]
    key, docs = req["item"]["id"], req["docs"]
    counts = Counter()
    events = record.get("history", []) + (
        [record["value"]] if "value" in record else []
    )
    for row in events:
        # meter.attempts verifies matching provider, attempt, document hash and usage.
        for item in meter.attempts(row, key, docs, cfg, seen):
            counts["calls"] += 1
            if not item["known"] or not item["response_id"]:
                counts["unknown"] += 1
                continue
            meta, _ = judge_archive.read(item["response_id"], key, docs)
            pin, cached, pout = tariff(model, meta["created"])
            size, output = item["prompt"], item["completion"]
            run.check(model != "qwen" or size <= 128000, "Qwen 输入超出估价档位")
            hit = item["cache_read"] or 0
            counts["input"] += size
            counts["output"] += output
            counts["cached"] += hit
            counts["unknown_cache"] += item["cache_read"] is None
            counts["cost"] += ((size - hit) * pin + hit * cached + output * pout) / 1e6
    counts["retries"] = max(counts["calls"] - 1, 0)
    return counts


def collect():
    cases = run.f.frozen()
    seen, bills, votes, issues, gaps = set(), {}, {}, [], []
    for m in run.MODELS:
        source = run.sources(cases, m)
        jobs = list(run.schedule(source["stamp"]))
        bills[m] = counts = Counter(planned=len(jobs))
        for rnd, sid in jobs:
            rec = triple.read(run.location(m, rnd, sid))
            name = f"{study.MODELS[m]} {sid} 第{rnd}轮"
            if not rec:
                gaps.append(name + " 未开始")
                continue
            run.check(
                all(
                    rec.get(k) == v
                    for k, v in run.identity(m, rnd, sid, source).items()
                ),
                "来源不匹配 " + name,
            )
            counts.update(account(m, rec, cases[sid], source["stamp"]["config"], seen))
            if rec.get("current") or "value" not in rec:
                gaps.append(name + " 正在处理或归档不完整")
                continue
            try:
                value = run.read_vote(rec, m, rnd, sid, source, cases[sid])
                run.check(value["decision"] in run.VALID, "未得出有效判定")
            except ValueError:
                gaps.append(name + " 无法通过重放验证")
                continue
            votes[m, rnd, sid] = value["decision"]
            counts["ok"] += 1
            if value.get("citation_issues"):
                issues.append(name + "（" + "、".join(value["citation_issues"]) + "）")
                counts["warnings"] += 1
    return bills, votes, gaps, issues


def charges(bills, gaps, issues):
    out = [
        "# 早期九题补判与 17 题五维汇总",
        "",
        "费用仅统计新增的第二轮和 Qwen VN09 首轮补判。同一评委对同一副本每轮最多计一次判定，校验重试也纳入费用。",
        "",
        "|评委|有效 / 计划|缺判或未完成|引用异常|请求|其中重试|输入 token|其中缓存命中|输出 token|用量不明|估算元|",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    total = Counter()
    for row in bills.values():
        total.update(row)
    for m, r in [*bills.items(), ("合计", total)]:
        price = f"{r['cost']:.4f}" if r["calls"] > r["unknown"] else "—"
        out.append(
            f"|{study.MODELS.get(m, m)}|{r['ok']}/{r['planned']}|{r['planned'] - r['ok']}|"
            f"{r['warnings']}|{r['calls']}|{r['retries']}|{r['input']:,}|{r['cached']:,}|"
            f"{r['output']:,}|{r['unknown']}|{price}|"
        )
    out += [
        "",
        "按归档响应估算，每百万 token 依次列未命中输入、缓存命中和输出的人民币价格。"
        "DeepSeek 为 9、0.30、27，按北京时间工作日 9–12 时和 14–18 时为高峰，其余减半。"
        "Kimi 为 13、1.30、68，默认缓存写入与普通输入同价。Qwen 为 0.80、0.16、2。"
        f"缺少缓存字段的 {total['unknown_cache']} 次按未命中估算。用量不明或仍在执行的请求未估价。实际以账单为准。",
    ]
    if issues:
        out += [
            "",
            "仅诊断保留判定并标记引用异常，未改首轮原档或正式成绩。",
            "",
            *("- " + n for n in issues),
        ]
    if gaps:
        out += ["", "本轮尚未齐全，暂不汇总双轮表现。", "", *("- " + g for g in gaps)]
    return out


def combined(votes):
    rows = [
        r
        for r in study_cases.diagnostics("", None)
        if r["kind"] in {"完整副本", "五维"}
    ]
    early = {r["uid"]: r for r in rows if r["kind"] == "完整副本"}
    if (
        len(early) != 30
        or len(rows) != 61
        or len({r["key"] for r in rows}) != 30
        or len({r["key"][0] for r in rows}) != 17
        or any(
            r["expected"] not in run.VALID
            or any(
                len(r["votes"].get(m, [])) != 2
                or any(v.get("decision") not in run.VALID for v in r["votes"][m])
                for m in study.MODELS.values()
            )
            for r in rows
        )
    ):
        return ["", "合并视图未齐全，暂不统计双轮判定。"]
    for (m, rnd, sid), v in votes.items():
        run.check(
            early[sid]["votes"][study.MODELS[m]][rnd - 1]["decision"] == v,
            "合并视图与重放不一致",
        )
    out = [
        "",
        "## 完整副本的双轮判定",
        "",
        "早期九题 30 份使用原版 A，Main 八题 31 份使用新版提示词。两组按预设答案汇总，片段、旧版及重试不重复计入。以下仅描述定向样本。",
        "",
        "|评委|首轮符合预设|次轮符合预设|两轮合计|两轮均对|两轮均偏离|改判份数|",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for m in study.MODELS.values():
        matches = [
            [v["decision"] == r["expected"] for v in r["votes"][m]] for r in rows
        ]
        first, second = map(sum, zip(*matches, strict=True))
        good = sum(all(a) for a in matches)
        bad = sum(not any(a) for a in matches)
        out.append(
            f"|{m}|{first}/61|{second}/61|{first + second}/122|{good}|{bad}|{61 - good - bad}|"
        )

    def tally(r):
        return tuple(
            sum(
                r["votes"][m][i]["decision"] != r["expected"]
                for m in study.MODELS.values()
            )
            for i in (0, 1)
        )

    out.extend(
        [
            "",
            "## 同一副本、同一轮次的三方差异",
            "",
            "|范围|首轮分歧|次轮分歧|次轮新增分歧|两轮均有分歧|首轮共同偏离|次轮共同偏离|",
            "|---|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for title, group in [
        ("早期九题", list(early.values())),
        ("Main 八题", [r for r in rows if r["kind"] == "五维"]),
        ("合计", rows),
    ]:
        pairs = [tally(r) for r in group]
        a, b = [sum(0 < p[i] < 3 for p in pairs) for i in (0, 1)]
        both = sum(0 < i < 3 and 0 < j < 3 for i, j in pairs)
        out.append(
            f"|{title}（{len(group)} 份）|{a}|{b}|{b - both}|{both}|{sum(i == 3 for i, j in pairs)}|{sum(j == 3 for i, j in pairs)}|"
        )

    human = {
        v["code"]
        for v in (study.audit_payload("results") or {}).get("rows", [])
        if v.get("human") and v["source"] == "副本"
    }
    out += [
        "",
        "## 可选人工抽查",
        "",
        "每条条件只列一项，优先核对标签来源薄弱、同轮三家均偏离或两轮合计至少四次偏离的副本。"
        "分歧不等于误判。人工看过某条判词也不能算作对整组的独立盲评。",
        "",
    ]

    def review(r):
        if r["kind"] == "完整副本":
            return (
                "人工盲评明确" if r.get("blind") in run.VALID else "盲评存疑，助手补评"
            )
        variant = (
            "E"
            if r["variant"] == "equivalent"
            else ("P" if r["expected"] == "PASS" else "F")
        )
        return (
            "有人复审过该版本判词"
            if r["uid"][1:] + variant in human
            else "助手预设，未查到该版本人工复审"
        )

    cases = {}
    for r in rows:
        a, b = tally(r)
        if (
            max(a, b) == 3
            or a + b >= 4
            or (r["kind"] == "完整副本" and r.get("blind") not in run.VALID)
        ):
            cases.setdefault(r["key"], []).append(r)
    for key, items in cases.items():
        link = f"http://127.0.0.1:8527/?task={key[0]}#cases/{key}/{items[0]['kind']}"
        text = []
        for r in items:
            a, b = tally(r)
            tag = "正例" if r["expected"] == "PASS" else "反例"
            text.append(f"{r['uid']} {tag}，首轮 {a}/3、次轮 {b}/3 偏离，{review(r)}")
        out.append(f"- [{key} {items[0]['title']}]({link}) " + "。".join(text) + "。")
    return out


def report():
    bills, votes, gaps, issues = collect()
    lines = charges(bills, gaps, issues)
    if not gaps:
        lines += combined(votes)
    return "\n".join(lines)


if __name__ == "__main__":
    print(report())
