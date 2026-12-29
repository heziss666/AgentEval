"""Offline final-label comparison of two rounds and archived references."""

from pathlib import Path
from html import escape as e
import sys
from .natural51 import BASE, inputs
from . import qwen_audit as q

MODELS = {"Kimi": "kimi", "DeepSeek": "deepseek"}
valid = {"PASS", "FAIL"}


def stats(rows, m):
    vals = [(x["post"], *x[m]) for x in rows]
    common = [(y, a, b) for y, a, b in vals if a in valid and b in valid]
    rounds = []
    for i in [1, 2]:
        pairs = [(v[0], v[i]) for v in vals if v[i] in valid]
        rounds.append(
            dict(
                correct=sum(y == z for y, z in pairs),
                valid=len(pairs),
                false_pass=sum(y == "FAIL" and z == "PASS" for y, z in pairs),
                false_fail=sum(y == "PASS" and z == "FAIL" for y, z in pairs),
                missing=len(vals) - len(pairs),
            )
        )
    crit = [
        x["id"]
        for x in rows
        if x.get("critical") and x["post"] == "FAIL" and "PASS" in x[m]
    ]
    return dict(
        rounds=rounds,
        both=len(common),
        agree=sum(a == b for y, a, b in common),
        consistent_correct=sum(y == a == b for y, a, b in common),
        consistent_wrong=sum(y != a == b for y, a, b in common),
        critical=crit,
    )


def load_data(dst):
    ref = q.load(dst / "AgentEval-51条复核校准.json")["rows"]
    assert (
        q.b.digest([(x["id"], x["criterion"], x["post"]) for x in ref])
        == "9b9bff2e3a4e6ff27e721c8bbfecce4ce8709cb704fa4bf7153cf006d03a9fcc"
    )
    results = {}
    for m, slug in MODELS.items():
        cfg, src = inputs(slug)
        folder = BASE / slug
        manifest = q.load(folder / "manifest.json")
        cfg["ready"] = True
        assert cfg == manifest["config"] and manifest["inputs"] == {
            k: s["hashes"] for k, s in src.items()
        }
        records = []
        for x in ref:
            key = x["id"]
            s = src[key]
            p = s["request"]
            assert x["en"] == p["item"]["text"] and x["criterion"] == p["item"]["id"]
            x[m] = []
            x[m + "_details"] = []
            for i in [1, 2]:
                rec = q.load(folder / f"{i}-{key}.json")
                v = rec["value"]
                assert (
                    rec["input"] == s["checksum"]
                    and v["request_hashes"][0] == s["hashes"]
                )
                assert all(
                    h["user"] == s["hashes"]["user"] for h in v["request_hashes"]
                )
                for ev in v.get("evidence", []):
                    assert (
                        ev["quote"]
                        == p["docs"][ev["file"]].splitlines()[ev["line_start"] - 1]
                    )
                if v["decision"] in valid:
                    assert v["response_model"] == cfg["model"]
                x[m].append(v["decision"])
                x[m + "_details"].append(rec)
                records.append(rec)
        assert max(x["end"] for x in records[::2]) <= min(
            x["start"] for x in records[1::2]
        )
        calls = [item for rec in records for item in [*rec["history"], rec]]
        results[m] = dict(
            config=cfg,
            tokens=sum(
                v["value"].get("usage", {}).get("total_tokens", 0) for v in calls
            ),
            requests=sum(len(v["value"]["attempts"]) for v in calls),
            elapsed_s=round(sum(v["value"]["elapsed_s"] for v in calls), 1),
            errors=[
                v["value"]["attempts"]
                for v in calls
                if v["value"]["attempts"] != ["ok"]
            ],
        )
    return ref, results


def table(cols, rows):
    def line(t, row):
        return "<tr>" + "".join(f"<{t}>{e(str(x))}</{t}>" for x in row) + "</tr>"

    return (
        "<div class=wide><table>"
        + line("th", cols)
        + "".join(line("td", row) for row in rows)
        + "</table></div>"
    )


def render(dst):
    ref, cost = load_data(dst)
    revision = dict(
        version="natural51-v2",
        parent=q.b.digest([(x["id"], x["criterion"], x["post"]) for x in ref]),
        source="用户确认的第二次复核",
        changes={
            "H01": {
                "from": "PASS",
                "to": "FAIL",
                "reason": "只识别了 10001 号更正，交付未将它关联到 4 月 21 日原始存入的 900 美元。",
            }
        },
        confirmed={"H19": "PASS", "H20": "FAIL", "H21": "FAIL"},
    )
    byid = {x["id"]: x for x in ref}
    assert byid["H01"]["criterion"] == "B.06.02" and byid["H01"]["post"] == "PASS"
    assert all(byid[k]["post"] == v for k, v in revision["confirmed"].items())
    byid["H01"]["post"] = "FAIL"
    revision["labels"] = {x["id"]: x["post"] for x in ref}
    revision["digest"] = q.b.digest(revision["labels"])
    label_path = BASE / "labels-v2.json"
    if label_path.exists():
        assert q.load(label_path) == revision
    else:
        q.save(label_path, revision, required=True)
    q.save(dst / "真实交付51条-复核标签v2.json", revision, required=True)
    groups = {
        "全部": ref,
        "最初两题": ref[:24],
        "后七题": ref[24:],
        "Main": [x for x in ref if x["task"] in "TF"],
    }
    for agent in ["Codex", "DSH"]:
        groups[agent] = [x for x in ref if x["agent"] == agent]
    groups["三者双轮均有效"] = [
        x for x in ref if all(set(x[m]) <= valid for m in [*MODELS, "Qwen"])
    ]
    report = {}
    html = """<!doctype html><html lang=zh-CN><meta charset=utf-8><meta name=viewport content="width=device-width, initial-scale=1"><title>真实交付双轮评分</title>
    <style>body{max-width:1060px;margin:30px auto;padding:0 5%;color:#1a3543;background:#f4f8f7;font:16px/1.7 "Microsoft YaHei",sans-serif}h2{margin-top:32px}summary,b{color:#07665d;font-weight:bold}summary{cursor:pointer}details{background:white;padding:14px;margin:10px 0;border:1px solid #cedddd;border-radius:10px;overflow-wrap:anywhere}.wide{overflow:auto}table{border-collapse:collapse;width:100%;white-space:nowrap;background:white;font-size:15px}td,th{padding:9px;border-bottom:1px solid #dde8e8;text-align:right}th{background:#153f51;color:white}td:first-child{text-align:left}small{color:#536c7a}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#eef4f6;padding:10px}</style>
    <small>AgentEval　/　51 条真实交付 · 第二次复核 v2</small><h1>两轮独立评分，哪些判断可以复现？</h1>
    <p>9 道题，51 条单项条件，32 条符合、19 条不符合。Kimi 和 DeepSeek 各发起两轮独立评分，不复用上轮输出。Qwen、Astra、Terra 只读历史记录。使用原始答卷和复核后的标签，不改变正式成绩。</p>
    <p><b>本次只改 H01，从符合改为不符合。</b>交付只识别了 10001 号更正，未指明原存款日期和金额。H19 仍为符合，H20、H21 仍为不符合。五个模型两轮都拒绝了 H01，所以每轮各增加一次命中。仅离线重算，历史判定不变。</p>
    <p>命中按已判样本统计，未决和异常单列。一致率只看两轮都已判的样本。两轮均错表示两次都给出同一错误结论。误放为把不符合判为通过，误拒相反。</p>"""
    for name, rows in groups.items():
        summary = []
        report[name] = {}
        for model in [*MODELS, "Qwen"] + (
            ["Astra", "Terra"] if name == "最初两题" else []
        ):
            s = stats(rows, model)
            report[name][model] = s
            a, b = s["rounds"]
            summary.append(
                [
                    model,
                    *[str(t["correct"]) + "/" + str(t["valid"]) for t in (a, b)],
                    str(s["agree"]) + "/" + str(s["both"]),
                    s["consistent_correct"],
                    s["consistent_wrong"],
                    *[
                        str(a[k]) + " / " + str(b[k])
                        for k in ("false_pass", "false_fail", "missing")
                    ],
                ]
            )
        html += f"<h2>{name} · {len(rows)} 条</h2>" + table(
            [
                "模型",
                "第一轮",
                "第二轮",
                "一致",
                "两轮均对",
                "两轮均错",
                "误放 1 / 2",
                "误拒 1 / 2",
                "未决或异常 1 / 2",
            ],
            summary,
        )
        if name == "最初两题":
            for m, s in report[name].items():
                passed = (
                    min([t["correct"] for t in s["rounds"]] + [s["agree"]]) >= 22
                    and not s["critical"]
                )
                html += f"<p>{m}　{'达到' if passed else '未达到'}历史筛查门槛。关键负例误放　{'、'.join(s['critical']) or '无'}。</p>"
            html += "<small>两轮各至少 22/24，轮间至少一致 22/24，关键负例没有误放。复核后的历史样本只用于回归，不能替代新题独立验收。</small>"
    extra = []
    for m in ("Astra", "Terra"):
        subset = [x for x in ref[24:] if x.get(m)]
        extra.append([m, len(subset), sum(x[m][0] == x["post"] for x in subset)])
    html += (
        "<h2>后七题的历史单轮记录</h2>"
        + table(["Judge", "实际覆盖", "判对"], extra)
        + "<p>两位历史 Judge 各自只评了后七题的一部分，不能合并计算某一个模型的 51 条表现。</p>"
    )
    html += (
        "<p>两种 Agent 的题目和正负例组成不同，不能用分组差距推断同模型偏好。两轮使用相同条件，不能当作 102 个独立样本。</p><h2>既有两轮用量（本次重算零调用）</h2>"
        + table(
            ["模型", "含重试请求", "有记录的 Token", "请求耗时总和（秒）"],
            [[m, v["requests"], v["tokens"], v["elapsed_s"]] for m, v in cost.items()],
        )
    )
    html += "<p>耗时不含等待限流的间隔，并发请求分别累计。失败调用可能没有用量，不能据此核账。</p><h2>51 条逐项结果</h2><p>优先展示任一新判定与标签不符或未决的样本。展开可查看理由和来源。</p>"
    for x in sorted(ref, key=lambda x: all(x[m] == [x["post"]] * 2 for m in MODELS)):
        html += (
            f"<details><summary>{x['id']}　{x['criterion']}　{x['agent']}　复核 {x['post']}　"
            + "　".join(m + " " + "/".join(x[m]) for m in MODELS)
            + "</summary><p>"
            + e(x["question"])
            + "</p><p>"
            + e(x["en"])
            + "</p>"
        )
        html += table(
            ["历史模型", "已有判定"],
            [[m, " / ".join(x[m])] for m in ("Astra", "Terra", "Qwen") if x.get(m)],
        )
        for m in MODELS:
            for n, rec in enumerate(x[m + "_details"], 1):
                v = rec["value"]
                html += (
                    f"<p><b>{m} 第 {n} 轮　{v['decision']}</b>　"
                    + e(v["reason"])
                    + "</p>"
                )
                if v.get("evidence"):
                    html += "<details><summary>引用原文</summary>"
                    for ev in v["evidence"]:
                        html += (
                            "<small>"
                            + e(ev["file"])
                            + "　L"
                            + str(ev["line_start"])
                            + "</small><pre>"
                            + e(ev["quote"])
                            + "</pre>"
                        )
                    html += "</details>"
        html += "</details>"
    target = dst / "真实交付51条-双轮评分-v2"
    target.with_suffix(".html").write_text(html + "</html>", "utf8")
    q.save(
        target.with_suffix(".json"),
        dict(revision=revision, metrics=report, usage=cost, rows=ref),
        required=True,
    )
    return report


if __name__ == "__main__":
    render(Path(sys.argv[1]))
