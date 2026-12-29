"""Full submissions, separate from the previous synthetic extracts."""

import json
import streamlit as st
from . import diagnostics as d, diagnostic_ui as ui, full_pairs as f, full_results as r


def review_title(path):
    answers = d.load(path)["answers"].values()
    assisted = sum(a["note"].startswith("【助手补评】") for a in answers)
    if assisted:
        return f"人工 {len(answers) - assisted} 条 + 助手补评 {assisted} 条 · {path.stem[:12]}"
    return "人工 · " + path.stem[:12]


def dashboard():
    all_cases = f.frozen()
    st.subheader("完整交付验证 · 原版 A")
    st.caption(
        "9 道题，15 对变体。保留最终回复和所有归档交付正文。此处含预期和判定，盲评请先用独立中文页面。"
    )
    with st.expander("中文盲评下载与结果导入"):
        from scripts.full_review import form_html

        batches = sorted(
            (f.ROOT / "blind").glob("*.json"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        if st.button("生成独立盲评批次"):
            form_html()
            st.rerun()
        if batches:
            batch = st.selectbox("盲评批次", [p.stem for p in batches])
            _, html = form_html(batch)
            st.download_button(
                "下载中文盲评网页",
                html.encode("utf8"),
                "30条中文盲评-" + batch[:8] + ".html",
                "text/html",
                on_click="ignore",
            )
        st.caption(
            "仅将网页交给评审人，批次映射留在项目中。人工结果另存，争议或同判均排除整对。"
        )
        file = st.file_uploader("已完成的评审结果 JSON", type="json")
        if file and st.button("另存为人工标签版本"):
            path = r.store_labels(
                json.loads(file.getvalue().decode("utf-8-sig")), all_cases
            )
            st.success("已保存 " + path.stem[:12])
    paths = {p.stem: p for p in (f.ROOT / "reviews").glob("*.json")}
    col1, col2 = st.columns(2)
    with col1:
        model = ui.option("Judge", ui.A_MODELS, "full_model")
    with col2:
        version = ui.option(
            "标签",
            {
                "preset": "原始预设",
                **{k: review_title(path) for k, path in paths.items()},
            },
            "full_labels",
        )
    cases = all_cases
    if version != "preset":
        cases, excluded = r.select(cases, r.labels_for(d.load(paths[version]), cases))
        st.caption(
            f"排除 {len(excluded)} 对　"
            + "　".join(k + " " + v for k, v in excluded.items())
        )
    if not cases:
        st.info("没有可用于正反对照的配对。")
        return
    record = r.verify(all_cases, model)
    rows = {k: v for k, v in record["rows"].items() if k in cases}
    stat = d.summarize(cases, rows)
    st.caption(
        record["stamp"]["config"]["model"]
        + "　·　"
        + f.HASH[:12]
        + "　·　未完成配对时只显示暂算结果。"
    )
    ui.scores(stat)
    stats = r.breakdown(cases, rows)
    entries = []
    for name, item in stats.items():
        c = item["metrics"]
        entries.append(
            {
                "分组": name,
                "符合预期": ui.frac(c["correct"], c["valid"]),
                "正反均对": ui.frac(c["both"], c["pairs"]),
                "误拒": ui.frac(c["false_fail"], c["positive"]),
                "误放": ui.frac(c["false_pass"], c["negative"]),
                "样本": " ".join(item["ids"]),
            }
        )
    st.dataframe(entries, hide_index=True)
    ui.download(
        dict(
            corpus=f.HASH,
            model=model,
            version="A",
            labels=version,
            cases=cases,
            rows=rows,
            metrics=stat,
            groups=stats,
        ),
        "full-" + model + ".json",
        "下载本版本判定和证据",
    )
    st.download_button(
        "下载异常及待核清单",
        d.issues(cases, rows, model, "A"),
        "full-check-" + model + ".csv",
        "text/csv",
        on_click="ignore",
    )
    names = {}
    for pid in d.PAIRS:
        key = "完整/" + pid
        a, b = ui.runs.pair_ids(key)
        if a not in cases:
            continue
        status = " / ".join(rows.get(k, {}).get("decision", "待运行") for k in (a, b))
        names[key] = ui.pairname(cases, key) + "　·　" + status
    pid = ui.option("对照样本与证据", names, "full_pid")
    ui.pair_detail(cases, pid, rows)
    st.button(
        "转到单对试跑设置",
        on_click=ui.to_replay,
        args=(pid, model),
        key="full_to_trial",
    )
