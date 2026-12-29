"""Only finalized, matched first attempts go into head-to-head numbers."""

import csv
import html
import io
import json
import re
from pathlib import Path
from .scoring import mean, summary


def proposed(item):
    """A reviewer can explicitly override even a positive suggestion back to pending."""
    if item.get("review") or item["decision"] != "REVIEW":
        return item["decision"]
    return item.get("suggestion", "REVIEW")


def preview(r, sheet):
    if not sheet or sheet["engine"] != "judge" or sheet["state"] != "finished":
        return None
    task = json.loads(r["snapshot"])
    return summary(task, {key: proposed(v) for key, v in sheet["items"].items()})


def evidence_text(item):
    lines = [
        f"{v['file']} · L{v['line_start']}–{v['line_end']} · {v['quote']}"
        for v in item.get("evidence", [])
    ]
    if not lines and item.get("checked"):
        lines.append(
            "核查范围　"
            + "，".join(f"{name} 共 {n} 行" for name, n in item["checked"].items())
        )
    if item.get("review"):
        lines.append("复核依据　" + item["review"]["evidence"])
    return "\n".join(lines)


def latest(db, eid):
    return [(r, db.sheet(r["id"])) for r in db.runs(eid)]


def comparable(r, a):
    return r["state"] == "succeeded" and a and a["summary"]["score"] is not None


def compare(db, eid):
    rows = [(r, a) for r, a in latest(db, eid) if r["attempt"] == 1]
    agents = sorted({r["agent"] for r, a in rows})
    tasks = sorted({r["task"] for r, a in rows})
    paired = []
    mismatch = []
    high = perfect = diff = ngroups = 0
    stats = {}
    for task in tasks:
        cells = [(r, s) for r, s in rows if r["task"] == task]
        if not all(comparable(r, s) for r, s in cells) or len(cells) != len(agents):
            mismatch.append(task + " · 未全部评分")
            continue
        if (
            len(
                {
                    (s["fingerprint"], json.loads(r["snapshot"])["input_hash"])
                    for r, s in cells
                }
            )
            != 1
        ):
            mismatch.append(task + " · 评分或题包版本不同")
            continue
        paired.append(task)
        data = [s["summary"] for r, s in cells]
        high += all(x["score"] >= 90 for x in data)
        perfect += all(x["passed"] == x["n"] for x in data)
        for group in zip(*(x["groups"] for x in data)):
            ngroups += 1
            diff += len({g["state"] for g in group}) > 1
    for name in agents:
        mine = [(r, a) for r, a in rows if r["agent"] == name]
        matched = [a["summary"] for r, a in mine if r["task"] in paired]
        stats[name] = dict(
            mean=mean([s["score"] for s in matched]),
            success=sum(r["state"] == "succeeded" for r, _ in mine),
            perfect=sum(s["passed"] == s["n"] for s in matched),
            high=sum(s["score"] >= 90 for s in matched),
            passed=sum(s["passed"] for s in matched),
            possible=sum(s["n"] for s in matched),
        )
    return dict(
        agents=stats,
        paired=len(paired),
        keys=paired,
        excluded=mismatch,
        planned=len(tasks),
        perfect=perfect,
        high=high,
        diff=diff,
        ngroups=ngroups,
    )


def regress(db, a, b, agent, allow_model=False):
    def batch(eid):
        return {
            r["task"]: (r, s)
            for r, s in latest(db, eid)
            if r["agent"] == agent and r["attempt"] == 1
        }

    left, right = batch(a), batch(b)
    differences = []
    changes = []
    keys = []
    for key in sorted(set(left) | set(right)):
        if key not in left or key not in right:
            differences.append(key + " · 题目未配对")
            continue
        (r, x), (t, y) = left[key], right[key]
        bad = [
            k
            for k in ("mode", "timeout", "model")
            if r[k] != t[k] and not (k == "model" and allow_model)
        ]
        for attr in ["policy", "sandbox", "versions"]:
            if json.loads(db.exp(a)["config"]).get(attr) != json.loads(
                db.exp(b)["config"]
            ).get(attr):
                bad.append(attr)
        if (
            json.loads(r["snapshot"])["input_hash"]
            != json.loads(t["snapshot"])["input_hash"]
        ):
            bad.append("input")
        if not (comparable(r, x) and comparable(t, y)):
            bad.append("未完成")
        elif x["fingerprint"] != y["fingerprint"]:
            bad.append("评分配置")
        if bad:
            differences.append(key + " · " + ", ".join(bad))
            continue
        keys.append(key)
        for cid, i in x["items"].items():
            j = y["items"][cid]
            if i["decision"] != j["decision"]:
                changes.append(
                    {
                        "条件": cid,
                        "基线": i["decision"],
                        "当前": j["decision"],
                        "趋势": "改善" if j["decision"] == "PASS" else "退化",
                    }
                )
    return dict(
        paired=len(keys),
        keys=keys,
        changes=changes,
        differences=differences,
        baseline=mean([left[k][1]["summary"]["score"] for k in keys]),
        current=mean([right[k][1]["summary"]["score"] for k in keys]),
    )


def public_text(v):
    """Mask common private strings in free-form notes and model output."""
    if v is None:
        return ""
    text = re.sub(
        r"(?i)(?:\bBearer\s+|\b(?:api[_-]?key|password|token)\s*[:=]\s*)\S+|\bsk-[\w-]{8,}",
        "[凭据已隐藏]",
        str(v),
    )
    return re.sub(
        r"(?i)(?:\b[a-z]:[\\/]|\\\\[^\\\s]+\\|/(?:home|users|mnt|var|tmp|root|opt|private)/)[^\n\r，。]*",
        "[本地路径已隐藏]",
        text,
    )


def report_items(r, s):
    groups = {g["id"]: g["state"] for g in s["summary"]["groups"]} if s else {}
    for g in json.loads(r["snapshot"])["groups"]:
        for c in g["items"]:
            key = c["id"]
            item = s["items"].get(key) if s else None
            yield (
                c,
                item or {"decision": "UNASSESSED", "reason": "未判定"},
                g,
                groups.get(g["id"], "UNASSESSED"),
            )


def csv_report(db, eid):
    f = io.StringIO(newline="")
    out = csv.writer(f)
    out.writerow(
        [
            "experiment",
            "source",
            "agent",
            "model",
            "task",
            "attempt",
            "state",
            "score_version",
            "score",
            "criterion",
            "machine",
            "suggestion",
            "effective",
            "reason",
            "review_count",
            "assessment_state",
            "lower",
            "upper",
            "score_fingerprint",
            "criterion_label",
            "group_id",
            "group_weight",
            "group_state",
            "route",
            "evidence",
            "judge_model",
            "judge_version",
            "preview_unverified",
            "judge_reason",
            "request_count",
            "criterion_original",
            "preview_group",
            "preview_decision",
            "engine",
            "base_version",
            "decision_source",
            "review_author",
            "review_evidence",
            "auto_policy",
            "split",
        ]
    )

    def safe(x):
        if isinstance(x, (int, float)):
            return x
        text = public_text(x)
        return "'" + text if text.lstrip().startswith(("=", "-", "+", "@")) else text

    for r, s in latest(db, eid):
        cfg = json.loads(s["config"]) if s else {}
        estimate = preview(r, s)
        trial_groups = (
            {g["id"]: g["state"] for g in estimate["groups"]} if estimate else {}
        )
        for criterion, i, group, group_state in report_items(r, s):
            out.writerow(
                [
                    safe(v)
                    for v in [
                        eid,
                        r["mode"],
                        r["agent"],
                        r["model"],
                        r["task"],
                        r["attempt"],
                        r["state"],
                        s["id"] if s else "",
                        s["summary"]["score"] if s else "",
                        criterion["id"],
                        i.get("machine"),
                        i.get("suggestion"),
                        i.get("decision"),
                        i.get("review", {}).get("reason", i.get("reason")),
                        i.get("rev"),
                        s["state"] if s else "not_started",
                        s["summary"]["lower"] if s else "",
                        s["summary"]["upper"] if s else "",
                        s["fingerprint"] if s else "",
                        criterion["zh"],
                        group["id"],
                        group["weight"],
                        group_state,
                        i.get("route"),
                        evidence_text(i),
                        cfg.get("model"),
                        cfg.get("version"),
                        estimate["score"] if estimate else None,
                        i["reason"] if i.get("suggestion") else "",
                        len(i.get("attempts", [])),
                        criterion["text"],
                        trial_groups.get(group["id"]),
                        proposed(i) if estimate else None,
                        s["engine"] if s else "",
                        s["base"] if s else "",
                        "Human"
                        if i.get("review")
                        else "Auto"
                        if i.get("policy")
                        else i.get("route"),
                        i.get("review", {}).get("author"),
                        i.get("review", {}).get("evidence"),
                        cfg.get("policy"),
                        json.loads(r["snapshot"])["split"],
                    ]
                ]
            )
    return f.getvalue().encode("utf-8-sig")


def html_report(db, eid):
    exp = db.exp(eid)

    def e(v):
        return html.escape(public_text(v))

    c = compare(db, eid)
    split = json.loads(db.runs(eid)[0]["snapshot"])["split"].title()
    content = [
        '<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">',
        "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none';style-src 'unsafe-inline'\">",
        "<title>AgentEval · 实验报告</title><style>",
        (Path(__file__).parent / "web" / "report.css").read_text("utf-8"),
        "</style><body><header><small>AGENTEVAL　/　JOBBENCH EASY</small>",
        f"<h1>{e(exp['name'])}</h1><b>实验来源　{e(exp['mode'])}　 · 　JobBench {e(split)} 原题子集</b>",
        "<p>合成演示，不能作为 Agent 成绩。</p>" if exp["mode"] == "demo" else "",
        f"<p>首次尝试中可比 {c['paired']}/{c['planned']} 题。每组全通过才得权重，按题等权。未验证隔离，不能用于公开排名。</p>",
    ]
    content.append("</header>")
    for excluded in c["excluded"]:
        content.append(f"<p>未纳入均分 · {e(excluded)}</p>")
    for name, v in c["agents"].items():
        content.append(
            f"<p>{name} · 可比题均分 {v['mean'] if v['mean'] is not None else '—'} · 成功 {v['success']}/{c['planned']}</p>"
        )
    rows = latest(db, eid)
    scored = [
        (r, s) for r, s in rows if r["attempt"] == 1 and s and s["engine"] == "auto"
    ]
    if scored:
        content.append(
            "<section><h2>自动评分与人工复核</h2><p>仅计已裁决项目。待核或异常不折算为零分。人工复核优先，历史模型判定保留在明细中。</p><table class='summary'><thead><tr><th>系统</th><th>任务</th><th>已裁决</th><th>人工复核</th><th>所得权重</th><th>得分</th></tr></thead><tbody>"
        )
        for r, s in scored:
            a = s["summary"]
            points = f"{a['score']:.2f}" if a["score"] is not None else "待定"
            reviews = sum(bool(x.get("review")) for x in s["items"].values())
            content.append(
                f"""<tr><td><a href="#run-{e(r["id"])}">{e(r["agent"])}</a></td><td>{e(json.loads(r["snapshot"])["title"])}</td><td>{a["done"]}/{a["n"]}</td><td>{reviews}</td><td>{a["earned"]}/{a["weight"]}</td><td><b>{points}</b></td></tr>"""
            )
        content.append("</tbody></table></section>")
    trials = [
        (r, preview(r, s)) for r, s in rows if r["attempt"] == 1 and preview(r, s)
    ]
    if trials:
        content.append(
            "<section><h2>首次尝试 · 含建议试算</h2><p>未核准的建议只用于复核。点击系统名称查看逐项证据。只有组内每条都通过才能获得该组权重。</p><table class='summary'><thead><tr><th>系统</th><th>任务</th><th>通过条件</th><th>通过组</th><th>所得权重</th><th>试算分</th></tr></thead><tbody>"
        )
        for run, est in trials:
            ng = sum(g["state"] == "PASS" for g in est["groups"])
            points = (
                f"{est['score']:.2f}"
                if est["score"] is not None
                else f"{est['lower']} – {est['upper']}"
            )
            content.append(f"""<tr><td><a href="#run-{e(run["id"])}">{e(run["agent"])}</a></td>
            <td>{e(json.loads(run["snapshot"])["title"])}</td><td>{est["passed"]}/{est["n"]}</td>
            <td>{ng}/{len(est["groups"])}</td><td>{est["earned"]}/{est["weight"]}</td><td><b>{points}</b></td></tr>""")
        content.append("</tbody></table></section>")
    for r, s in rows:
        estimate = preview(r, s)
        trial_groups = (
            {g["id"]: g["state"] for g in estimate["groups"]} if estimate else {}
        )
        title = json.loads(r["snapshot"])["title"]
        content.append(
            f"<section id='run-{e(r['id'])}'><h2>{e(r['agent'])}　/　{e(title)}</h2><small>{e(r['mode'])} · 第 {r['attempt']} 次 · {e(r['state'])}</small>"
        )
        if not s:
            content.append("<p>未评分</p>")
        else:
            a = s["summary"]
            value = (
                a["score"]
                if a["score"] is not None
                else f"待定 · {a['lower']} – {a['upper']}"
            )
            content.append(
                f"<p>版本 {s['id'][:10]} · {e(s['state'])} · {a['done']} 项已裁决 · 得分 {value}</p>"
            )
            if s["engine"] in {"judge", "auto"}:
                cfg = json.loads(s["config"])
                content.append(
                    f"<p>Judge · {e(cfg.get('model'))} · {e(cfg.get('version'))}</p>"
                )
                if s["engine"] == "auto":
                    content.append(
                        f"<p>自动评分 · {e(cfg['policy'])} · 来源版本 {e(s['base'] or '直接评分')}</p>"
                    )
                if estimate:
                    points = estimate["score"]
                    if points is None:
                        points = f"{estimate['lower']} – {estimate['upper']}"
                    content.append(
                        f"<p>含未核准建议的试算 · {points} 分，覆盖 {estimate['done']}/{estimate['n']}。不计入正式比较。</p>"
                    )
        content.append(
            "<table><thead><tr><th>评分组</th><th>评分条件</th><th>判定</th><th>说明</th></tr></thead><tbody>"
        )
        for criterion, i, group, group_state in report_items(r, s):
            draft = (
                f"<small>试算 {e(trial_groups[group['id']])}</small>"
                if estimate
                else ""
            )
            suggested = (
                f"<small class='{e(i['suggestion'])}'>建议 {e(i['suggestion'])}</small>"
                if i.get("suggestion")
                else ""
            )
            if i.get("policy"):
                suggested = f"<small>自动初判 {e(i['machine'])}</small>"
            if i.get("review"):
                suggested += f"<small>复核人 {e(i['review']['author'])}</small>"
                if i.get("suggestion"):
                    suggested += f"<small>模型理由 {e(i['reason'])}</small>"
            evidence = e(evidence_text(i)).replace("\n", "<br>")
            content.append(
                f"<tr><td>{e(group['id'])} · {group['weight']}<small>{e(group_state)}</small>{draft}</td>"
                f"<td><small>{e(criterion['id'])}</small>{e(criterion['zh'])}<small>{e(criterion['text'])}</small></td>"
                f"<td><b class='{e(i['decision'])}'>{e(i['decision'])}</b>{suggested}<small>{'人工复核' if i.get('review') else e(i.get('route'))}</small></td>"
                f"<td>{e(i.get('review', {}).get('reason', i['reason']))}<small>{evidence}</small></td></tr>"
            )
        content.append("</tbody></table></section>")
    return "".join(content) + "</body></html>"
