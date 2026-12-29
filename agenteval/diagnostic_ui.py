"""A read-only historical dashboard with explicit, isolated pair replays."""

from difflib import unified_diff
import json
import streamlit as st

from . import diagnostics as d, diagnostic_runs as runs
from .views import S, h, dt, metrics, render, table

SECTIONS = ["能力评测", "上下文消融", "Prompt 回归", "单对试跑", "人工复核"]
A_MODELS = {**d.MODELS, "deepseek": "DeepSeek"}
VERSIONS = {"A": "A · 原版", "B": "B · 加强版"}
STATES = dict(
    queued="已提交",
    running="判定中",
    finished="已完成",
    paused="等待续跑",
    interrupted="已中断",
    error="出现异常",
)
CONTEXT = {
    "full": "题面和组说明",
    "task": "仅题面",
    "group": "仅组说明",
    "neither": "均不提供",
}


def frac(n, total):
    return f"{n}/{total}" if total else "—"


def percent(n, total):
    return f"{100 * n / total:.0f}%" if total else "—"


def decision(v, expected):
    if v not in {"PASS", "FAIL"}:
        return {"REVIEW": "未决", "ERROR": "异常"}.get(v, "未运行")
    if v == expected:
        return "符合"
    return "误放" if v == "PASS" else "误拒"


def tag(value, ok):
    return '<span class="tag' + ("" if ok else " amber") + '">' + h(value) + "</span>"


def pairname(cases, pid):
    x, y = runs.pair_ids(pid)
    return f"{x} / {y}　{cases[x]['name']}"


def option(label, choices, key, **kwargs):
    if S.get(key) not in choices:
        S.pop(key, None)
    return st.selectbox(
        label, list(choices), format_func=choices.get, key=key, **kwargs
    )


def box(title, value):
    render(
        '<div class="sheet"><div class="cap">'
        + h(title)
        + "</div>"
        + h(value)
        + "</div>"
    )


def download(data, file, title):
    st.download_button(
        title,
        json.dumps(data, ensure_ascii=False, indent=2).encode("utf8"),
        file,
        "application/json",
        on_click="ignore",
        icon=":material/download:",
    )


def verdict(sample, v):
    chk = d.inspect(sample, v)
    name = chk["decision"]
    render(tag(name, name == sample["expected"]) + "　" + h(" · ".join(chk["flags"])))
    if chk["conflict"]:
        st.warning("理由结尾与判定字段相反，请人工核实。仍按结构化字段计分。")
    if v.get("reason"):
        st.text(v["reason"])
    if v.get("evidence"):
        for e in v["evidence"]:
            render(
                f'<div class="proof"><small>{h(e["file"])}　L{h(e["line_start"])}</small><br>{h(e["quote"])}</div>'
            )
    if chk["missing"]:
        st.caption(
            "未覆盖预设行　"
            + "、".join(chk["missing"])
            + "。可结合原文复查其他有效证据。"
        )
    elif not chk["refs"]:
        st.caption("没有可定位的引用。")
    st.caption(
        f"{v.get('response_model', '')}　{v.get('usage', {}).get('total_tokens', '—')} tokens"
    )


def material(cases, pid):
    x, y = runs.pair_ids(pid)
    a, b = cases[x], cases[y]
    p = a["request"]
    st.markdown(f"**{pid}　{a['name']}**")
    st.text(p["item"]["text"])
    st.caption("预设口径　" + a["rule"])
    with st.expander("原题、评分组与完整交付"):
        st.text(p["task"]["prompt"])
        st.text("评分组　" + p["group"]["question"])
        for k in (x, y):
            st.markdown("**" + k + "**")
            for i, (name, body) in enumerate(cases[k]["request"]["docs"].items()):
                st.caption(name)
                st.code(
                    "\n".join(
                        f"{i}:{n} | {line}"
                        for n, line in enumerate(body.splitlines(), 1)
                    ),
                    language=None,
                    wrap_lines=True,
                )
    for name, body in p["docs"].items():
        other = b["request"]["docs"][name]
        if other != body:
            st.caption(f"关键差异　{name}　− {x}　+ {y}")
            diff = unified_diff(body.splitlines(), other.splitlines(), n=1, lineterm="")
            st.code("\n".join(list(diff)[2:]), language="diff", wrap_lines=True)


def pair_detail(cases, pid, rows):
    material(cases, pid)
    for col, k in zip(st.columns(2), runs.pair_ids(pid)):
        with col:
            s = cases[k]
            st.markdown(f"**{k} · 预期 {s['expected']}**")
            verdict(s, rows.get(k, {}))


def scores(c):
    metrics(
        [
            ("符合预期", frac(c["correct"], c["valid"])),
            ("正反均对", frac(c["both"], c["pairs"])),
            ("误拒 / 正例", frac(c["false_fail"], c["positive"])),
            ("误放 / 反例", frac(c["false_pass"], c["negative"])),
            ("引用覆盖", frac(c["covered"], c["eligible"])),
        ]
    )
    st.caption(
        f"有效返回 {c['valid']}/{c['total']}　·　协议重试 {c['retries']}　·　未决 {c['review']}　·　错误 {c['error']}　·　未运行 {c['pending']}　·　未完成配对 {c['partial_pairs']}　·　疑似理由冲突 {c['conflict']}"
    )
    if c["partial_pairs"]:
        st.warning("未完成的配对不进入分母，当前为暂算结果。")


def to_replay(pid, model):
    S.diag_section = "单对试跑"
    S.trial_pid = pid
    S.trial_model = model


def capabilities(all_cases):
    versions = {r["version"]: r for r in d.label_versions(all_cases)}
    cols = st.columns([1, 1.2, 1, 1.4])
    with cols[0]:
        split = option(
            "样本集", {"holdout": "新样本 · 10", "dev": "原样本 · 20"}, "diag_split"
        )
    with cols[1]:
        model = option(
            "Judge",
            {
                "qwen": "Qwen Plus",
                "kimi": "Kimi K3.1 Pro",
                "deepseek": "DeepSeek V4 Pro",
            },
            "diag_model",
        )
    with cols[2]:
        version = option(
            "提示词",
            {"A": VERSIONS["A"]} if model == "deepseek" else VERSIONS,
            "diag_v",
        )
    with cols[3]:
        label = option(
            "标签来源",
            {
                "preset": "预设 · 未独立盲标",
                **{k: "人工导入 · " + k[:8] for k in versions},
            },
            "diag_labels",
        )
    original = {k: s for k, s in all_cases.items() if s["split"] == split}
    cases = d.selected(
        original, versions[label]["labels"] if label in versions else None
    )
    if label != "preset":
        st.caption(
            f"人工标签仅纳入两端均已决且预期相反的样本对。已排除 {(len(original) - len(cases)) // 2} 对，原预设不变。"
        )
        with st.expander("查看标签依据与排除原因"):
            mapping = versions[label]["labels"]
            table(
                ["样本", "预设", "人工", "依据", "计入"],
                [
                    (
                        k,
                        s["expected"],
                        mapping.get(k, {}).get("label", "未标"),
                        mapping.get(k, {}).get("reason", "—"),
                        "是" if k in cases else "否",
                    )
                    for k, s in original.items()
                ],
            )
    if not cases:
        st.info("没有完整、无争议且预期相反的配对。")
        return
    bundles = {m: d.history_bundle(m, split) for m in d.MODELS}
    if version == "A" and (
        model == "deepseek" or (d.ROOT / "fragments-v1" / "deepseek.json").exists()
    ):
        from .full_results import deepseek_fragments

        rec = deepseek_fragments()
        bundles["deepseek"] = dict(
            stamp=dict(rec["stamp"], sample=rec["stamp"]["corpus"]),
            variants={"A": rec["rows"]},
        )
    hist = {m: b["variants"][version] for m, b in bundles.items()}
    rows = {k: hist[model].get(k, {}) for k in cases}
    st.caption(
        "历史回放 · 合成交付片段 · 样本版本 "
        + bundles[model]["stamp"]["sample"][:10]
        + " · 只核对单项条件，不代表完整交付成绩。"
    )
    scores(d.summarize(cases, rows))
    dims = list(dict.fromkeys(s["dimension"] for s in cases.values()))
    left, right = st.columns([1, 1.24], gap="large")
    with left:
        st.subheader("五维度对照")
        st.caption("每行显示同一条件下判对的样本数。")
        chart = (
            '<div class="dj-chart"><div class="dj-row"><span>测试维度</span>'
            + "".join(f"<b>{A_MODELS[m]}</b>" for m in hist)
            + "</div>"
        )
        for dim in dims:
            chunk = {k: s for k, s in cases.items() if s["dimension"] == dim}
            chart += '<div class="dj-row"><span>' + h(dim) + "</span>"
            for m in hist:
                c = d.summarize(chunk, hist[m])
                ratio = percent(c["correct"], c["valid"]) if c["valid"] else "0%"
                chart += f'<div class="dj-meter"><i style="width:{ratio}"></i><b>{frac(c["correct"], c["valid"])}</b></div>'
            chart += "</div>"
        if len(hist) == 3:
            chart = chart.replace(
                'class="dj-row"',
                'class="dj-row" style="grid-template-columns:minmax(80px,1.5fr) repeat(3,minmax(50px,1fr));font-size:12px;gap:5px"',
            )
        render(chart + "</div>")
        with st.expander("各维度配对与偏差明细"):
            by_dim = []
            for dim in dims:
                c = d.summarize(
                    {k: s for k, s in cases.items() if s["dimension"] == dim}, rows
                )
                by_dim.append(
                    [
                        dim,
                        "、".join(k for k, s in cases.items() if s["dimension"] == dim),
                        frac(c["both"], c["pairs"]),
                        frac(c["false_fail"], c["positive"]),
                        frac(c["false_pass"], c["negative"]),
                        c["review"],
                    ]
                )
            table(["维度", "样本", "正反均对", "误拒", "误放", "未决"], by_dim)
            st.caption(
                "引用覆盖只检查是否引全预选行。未决计入有效返回，不能使配对通过。"
            )
    with right:
        st.subheader("定位异常")
        x, y = st.columns(2)
        filt = x.selectbox(
            "维度", ["全部维度"] + dims, key="diag_dim", label_visibility="collapsed"
        )
        flag = y.selectbox(
            "偏差类型",
            [
                "全部类型",
                "误拒",
                "误放",
                "理由冲突",
                "缺核查行",
                "引文无效",
                "口径待核",
                "未决",
                "接口异常",
                "未运行",
            ],
            key="diag_flag",
            label_visibility="collapsed",
        )
        found = {
            k: s
            for k, s in cases.items()
            if filt in ("全部维度", s["dimension"])
            and (flag == "全部类型" or flag in d.inspect(s, rows[k])["flags"])
        }
        pair_ids = list(dict.fromkeys(s["pair_id"] for s in found.values()))

        def choice(pid):
            a, b = runs.pair_ids(pid)
            status = " / ".join(
                decision(rows[k].get("decision", "PENDING"), cases[k]["expected"])
                for k in (a, b)
            )
            return f"{a}–{b}　{cases[a]['name']}　·　{status}"

        if pair_ids:
            pid = st.radio(
                "选择样本对",
                pair_ids,
                format_func=choice,
                label_visibility="collapsed",
                key=f"match_{split}_{flag}_{filt}_{label}",
            )
        else:
            pid = None
            st.info("当前没有匹配的样本。")
    if pid:
        with st.container(border=True):
            pair_detail(cases, pid, rows)
            st.button(
                "到单对试跑 · 使用原版 A",
                key="go_replay",
                icon=":material/play_arrow:",
                on_click=to_replay,
                args=(pid, model),
            )
    st.caption("导出所选模型、提示词及样本集的全部已纳入记录。筛选仅用于定位。")
    one, two = st.columns(2)
    name = f"{split}-{model}-{version}-{label[:8]}"
    with one:
        download(
            dict(
                model=model,
                version=version,
                split=split,
                labels=label,
                stamp=bundles[model]["stamp"],
                metrics=d.summarize(cases, rows),
                cases=cases,
                rows=rows,
            ),
            name + ".json",
            "导出评测结果",
        )
    with two:
        st.download_button(
            "导出异常复核清单",
            d.issues(cases, rows, model, version),
            name + "-issues.csv",
            "text/csv",
            icon=":material/download:",
            on_click="ignore",
        )


def context(cases):
    bundle = d.history_bundle("qwen", "context")
    rows = bundle["variants"]["A"]
    ids = ["N09", "N10", "N03", "N04"]
    st.subheader("同一条条件，改变背景后还会得到相同结论吗？")
    st.caption(
        "Qwen Plus · 提示词 A · 16 条历史判定。始终提供当前条件与同一交付，四种设置只改变题面和评分组说明。"
    )
    table(
        ["输入背景"] + [f"{k} · 应{cases[k]['expected']}" for k in ids],
        [
            [name]
            + [
                rows[mode + "-" + k]["decision"]
                + (
                    "  ✓"
                    if rows[mode + "-" + k]["decision"] == cases[k]["expected"]
                    else "  ×"
                )
                for k in ids
            ]
            for mode, name in CONTEXT.items()
        ],
    )
    st.info(
        "N09 的五个目标字段齐全。原题还要求另外四个字段，提供完整背景时出现误拒。N10 真正缺邮编，四次均被拒绝。N03 的误拒未随背景简化消失。"
    )
    k = st.radio("查看单项", ids, horizontal=True)
    s = cases[k]
    st.text(s["request"]["item"]["text"])
    with st.expander("展开条件与交付的正反差异"):
        material(cases, s["pair_id"])
    for j, (mode, name) in enumerate(CONTEXT.items()):
        if j % 2 == 0:
            cols = st.columns(2)
        with cols[j % 2].container(border=True):
            st.markdown("**" + name + "**")
            verdict(s, rows[mode + "-" + k])
    download(
        dict(
            model="qwen",
            version="A",
            labels="preset",
            stamp=bundle["stamp"],
            contexts=CONTEXT,
            cases={k: cases[k] for k in ids},
            rows=rows,
        ),
        "context-qwen.json",
        "导出上下文判定",
    )


def regression(all_cases):
    c1, c2 = st.columns(2)
    with c1:
        split = option("对照样本", d.SPLITS, "reg_split")
    with c2:
        model = option("对照模型", d.MODELS, "reg_model")
    cases = {k: s for k, s in all_cases.items() if s["split"] == split}
    bundle = d.history_bundle(model, split)
    ab = bundle["variants"]
    delta = d.changes(cases, ab["A"], ab["B"])
    metrics(
        [
            (k, str(len(delta[k])))
            for k in ["修复", "退步", "持续偏差", "持续正确", "未决或缺失"]
        ]
    )
    summary = []
    for version, rows in ab.items():
        c = d.summarize(cases, rows)
        usage = sum(r.get("usage", {}).get("total_tokens", 0) for r in rows.values())
        summary.append(
            [
                VERSIONS[version],
                frac(c["correct"], c["valid"]),
                frac(c["both"], c["pairs"]),
                c["false_pass"],
                c["false_fail"],
                frac(c["covered"], c["eligible"]),
                usage,
            ]
        )
    table(
        ["提示词", "符合预期", "正反均对", "误放", "误拒", "引用覆盖", "总 Token"],
        summary,
    )
    a, b = summary[0][-1], summary[1][-1]
    if a:
        st.caption(
            f"总 Token 变化 {b - a:+,}（{(b / a - 1):+.1%}）。原样本使用历史 A 结果，新样本按相反顺序交错判断。这里使用预设标签。"
        )
    with st.expander("查看 B 新增指令"):
        from scripts.judge_ab import GUIDE

        st.text(GUIDE)
    ordered = {
        k: f"{k} · {status} · {cases[k]['name']}"
        for status in ["修复", "退步", "持续偏差", "未决或缺失", "持续正确"]
        for k in delta[status]
    }
    k = option("逐条对照", ordered, "reg_case")
    with st.expander("查看目标条件与交付"):
        material(cases, cases[k]["pair_id"])
    for col, v in zip(st.columns(2), "AB"):
        with col.container(border=True):
            st.markdown("**" + VERSIONS[v] + "**")
            verdict(cases[k], ab[v].get(k, {}))
    with st.expander("探索性补测 · Kimi / H12"):
        st.caption("单例补测先 B 后 A，不计入主成绩。")
        repeat = d.history("kimi", "repeat")
        for v in "BA":
            st.markdown("**" + VERSIONS[v] + "**")
            verdict(all_cases["H12"], repeat[v]["H12"])
    download(
        dict(
            model=model,
            split=split,
            stamp=bundle["stamp"],
            labels="preset",
            cases=cases,
            delta=delta,
            results=ab,
        ),
        model + "-" + split + "-regression.json",
        "导出回归对照",
    )


def review(cases):
    st.subheader("独立盲标")
    st.write(
        "导出 30 份打乱顺序的交付与空白标签表。交给未看过预期或模型输出的复核人。文件含原题、单项条件和交付正文，仅限授权范围内使用。"
    )
    st.caption(
        "对照映射仅保存在本机。包内不含成对位置、预期标签、改动说明、核查行或模型判定。"
    )
    if st.button("生成盲标包", key="make_blind"):
        S.diag_blind = d.blind_pack(cases)
    if S.get("diag_blind"):
        batch, content = S.diag_blind
        st.download_button(
            "下载盲标包",
            content,
            "blind-" + batch[:8] + ".zip",
            "application/zip",
            on_click="ignore",
        )
    st.subheader("导入人工标签")
    st.caption(
        "上传原包中的 labels.csv。label 填 PASS、FAIL 或 DISPUTED，reason 写依据。可保留未审的空行。只有两端都已经确认且标签相反的配对才能参与人工口径统计。"
    )
    with st.form("labels_import"):
        file = st.file_uploader("选择已填写的 CSV", type=["csv"])
        accepted = st.checkbox("确认标签由复核人独立填写，未参考预设或模型判定")
        if st.form_submit_button("保存为新标签版本"):
            if file is None or not accepted:
                st.warning("需要已填写的文件和独立复核确认。")
            else:
                try:
                    version = d.import_labels(cases, file.getvalue())
                    st.success(
                        "已保存 "
                        + version[:8]
                        + "。在能力评测中切换标签来源可查看结果。"
                    )
                except (ValueError, OSError, d.csv.Error):
                    st.error(
                        "文件校验未通过，请检查批次、编号唯一性、样本版本、编码和标签依据。"
                    )
    versions = list(d.label_versions(cases))
    if versions:
        table(
            ["标签版本", "盲标批次", "已填", "争议", "可用配对"],
            [
                (
                    r["version"][:8],
                    r["batch"][:8],
                    len(r["labels"]),
                    sum(i["label"] == "DISPUTED" for i in r["labels"].values()),
                    len(d.selected(cases, r["labels"])) // 2,
                )
                for r in versions
            ],
        )
    else:
        st.info("尚未导入人工标签，历史统计使用预设标签。")
    st.caption(
        "带答案的事后异常清单请在「能力评测」里下载。可在本地表格记录人工原因和备注，不会覆盖原判定。"
    )


def run_info(cases, record):
    stamp = record["stamp"]
    pid = stamp["pair"]
    subset = {k: cases[k] for k in runs.pair_ids(pid)}
    key = record["id"]
    state = record["state"]
    st.caption(
        f"{stamp['config']['model']} · A · {dt(record['created'])} · {STATES[state]} · {key[:8]}"
    )
    if stamp["corpus"] != d.fingerprint(subset):
        st.warning("该批次样本版本与本机不一致，只能下载历史记录。")
        download(record, key + ".json", "下载记录")
        return
    if state in ("queued", "running"):
        st.info(
            "当前正在处理 "
            + str(record.get("current") or "排队请求")
            + "。完成后自动刷新，离开此页面也会继续。"
        )
    if record.get("problem"):
        st.warning(record["problem"])
    if state in ("paused", "interrupted", "error"):
        st.caption("只补发异常或未运行的交付，保留已完成的判定。")
        if st.button(
            "续跑未完成项 · 按量计费",
            key="retry_" + key,
            disabled=not runs.config(stamp["model"])["ready"],
        ):
            runs.submit(pid, stamp["model"], resume=key)
            st.rerun()
    scores(d.summarize(subset, record["rows"]))
    pair_detail(cases, pid, record["rows"])
    if record.get("history"):
        with st.expander("查看此前的异常请求"):
            st.json(record["history"])
    download(
        dict(
            record,
            cases=subset,
            labels="preset",
            metrics=d.summarize(subset, record["rows"]),
        ),
        key + ".json",
        "下载试跑 JSON",
    )


@st.fragment(run_every=3)
def watch(rid):
    record = runs.get(rid)
    if record["state"] not in ("running", "queued"):
        st.rerun()
    st.info(
        f"试跑 {rid[:8]}　{STATES[record['state']]} · {record.get('current') or '等待启动'}　已完成 {len(record['rows'])}/2。将自动刷新，可安全离开。"
    )


def trial(cases):
    records = list(runs.recent())
    busy = next((r for r in records if runs.running(r)), None)
    names = {pid: "片段 · " + pairname(cases, pid) for pid in d.PAIRS}
    if (d.ROOT / "full-v1" / "cases.json").exists():
        from . import full_pairs as f

        cases = {**cases, **f.frozen()}
        names = {
            **{
                "完整/" + pid: "完整交付 · " + pairname(cases, "完整/" + pid)
                for pid in d.PAIRS
            },
            **names,
        }
    st.subheader("独立重跑一对样本")
    c1, c2 = st.columns([2, 1])
    with c1:
        pid = option("目标条件", names, "trial_pid")
    with c2:
        model = option("试跑模型", A_MODELS, "trial_model")
    cfg = runs.config(model)
    with st.expander("检查即将发送的两份交付"):
        material(cases, pid)
    st.caption(
        f"发送到 {cfg['model']} · 原版 A。仅发送原题、评分组说明、当前单项条件和所选交付的全部正文。两次判定，含协议重试最多四次 API 请求。单独保存，不覆盖任何历史判定。"
    )
    if not cfg["ready"]:
        st.warning("该接口尚未就绪。请检查项目 .env，离线报告仍可使用。")
    if busy:
        watch(busy["id"])
    else:
        key = f"confirm_{pid}_{model}_{records[0]['id'] if records else 'first'}"
        checked = st.checkbox("确认发送这两份文本并按量计费", key=key)
        if st.button(
            "开始单对试跑",
            type="primary",
            disabled=not (checked and cfg["ready"]),
            key="trial_launch",
        ):
            S.trial_record = runs.submit(pid, model)
            st.rerun()
    if records:
        st.divider()
        st.subheader("试跑记录")
        opts = {
            r[
                "id"
            ]: f"{dt(r['created'])} · {A_MODELS[r['stamp']['model']]} · {names[r['stamp']['pair']]} · {STATES[r['state']]} · {r['id'][:8]}"
            for r in records
        }
        rid = option("查看已保存的批次", opts, "trial_record")
        active = next(r for r in records if r["id"] == rid)
        if not busy or busy["id"] != rid:
            run_info(cases, active)
    else:
        st.info("暂无单对试跑记录。历史结果可从「能力评测」查看。")


def page():
    render("""<style>
    .dj-chart{border-radius:12px;background:white;border:1px solid #dfe8ed;overflow:hidden}
    .dj-row{display:grid;grid-template-columns:minmax(100px,1.5fr) repeat(2,minmax(58px,1fr));gap:12px;align-items:center;padding:11px 14px;font-size:14px}
    .dj-row:first-child{background:#e8f0f4;color:#476076;font-size:13px}
    .dj-row:not(:last-child){border-bottom:1px solid #edf1f4}
    .dj-meter{position:relative;border-radius:5px;background:#edf1f4;overflow:hidden;text-align:center;font-size:13px;line-height:25px}
    .dj-meter i{position:absolute;left:0;top:0;bottom:0;background:#bde9dc}
    .dj-meter:last-child i{background:#c1dff5}
    .dj-meter b{position:relative;color:#174359}
    .dj-row>b{text-align:center}
    .proof{margin-bottom:6px;font-size:14px}
    </style>""")
    section = st.radio(
        "诊断工具",
        ["完整交付验证", *SECTIONS]
        if (d.ROOT / "full-v1" / "cases.json").exists()
        else SECTIONS,
        horizontal=True,
        key="diag_section",
        label_visibility="collapsed",
    )
    try:
        if section == "完整交付验证":
            from .full_ui import dashboard

            dashboard()
            return
        if section != "单对试跑":
            st.caption("本页为早期合成片段对照，与完整交付的验证结果分开统计。")
        cases = d.samples()
        [capabilities, context, regression, trial, review][SECTIONS.index(section)](
            cases
        )
    except FileNotFoundError as exc:
        st.warning(
            f"本机缺少 {exc.filename}。请先准备对应样本或历史文件。没有发起付费请求。"
        )
    except (ValueError, KeyError, TypeError, IndexError) as exc:
        st.error("样本或记录检查未通过，请核对本机版本。" + str(exc)[:150])
    except OSError:
        st.error("本地文件读写或启动进程失败，请检查试跑记录后再继续。")
