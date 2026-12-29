"""Manual entry for the fixed 16-case pilot in a Kimi session."""

import json
import subprocess
import sys
import time
import streamlit as st
from . import judge
from scripts.kimi_pilot import ROOT, DIGEST, cases, compare


def panel():
    if (
        judge.config().get("provider") != "moonshot-cn"
        or not (ROOT / "cases.json").exists()
    ):
        return
    st.subheader("Kimi 证据识别试验")
    st.caption(
        "先校验合成题，再向 Kimi 发送消防调度和接口文档的变体全文。16 条各判两轮，首次运行含重试最多 66 次请求，按量计费。每次只判一个条件。"
    )
    path = ROOT / "results.json"
    status = json.loads(path.read_text("utf8")) if path.exists() else {}
    if status:
        stamp = status["stamp"]
        if stamp.get("sample") != DIGEST:
            st.warning("已有试验与当前样本版本不同。")
            return
        rows = status["rows"]
        done = sum(v["decision"] != "ERROR" for v in rows.values())
        st.write(f"{stamp['config']['model']} · 已记录 {done}/32 · {status['state']}")
        if status.get("state") in ("paused", "probe_failed", "partial"):
            for v in [status.get("probe", {}), *rows.values()]:
                if v.get("decision") == "ERROR":
                    st.warning(v["reason"])
                    break
        if done == 32:
            table, pairs = compare(cases(), rows)
            st.caption(
                "每组对照两端都符合预期才计入分子。预期来自试验设计，尚未独立盲标。"
            )
            st.dataframe(pairs, hide_index=True)
            with st.expander("逐条对照与证据"):
                st.dataframe(table, hide_index=True)
                key = st.selectbox("轮次与样本", sorted(rows), key="kimi_case")
                st.text(rows[key]["reason"])
                for ref in rows[key].get("evidence", []):
                    st.text(
                        f"{ref['file']} · 第 {ref['line_start']} 行\n{ref['quote']}"
                    )
            return
        if (
            stamp.get("config") != judge.config()
            or stamp.get("policy") != judge.AUTO_POLICY
        ):
            st.warning("当前配置与未完成试验不一致，无法续跑。")
            return
        if (
            status["state"] in {"running", "cooldown", "probe"}
            and time.time() - status["updated"] < 300
        ):
            st.info("试验正在进行中，刷新可查看进度。")
            return
    if (
        status.get("state") != "finished"
        and judge.config()["ready"]
        and st.button("启动或继续 Kimi 试验", key="kimi_pilot")
    ):
        subprocess.Popen(
            [sys.executable, "-m", "scripts.kimi_pilot"],
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        st.info("已提交试验，刷新查看进度。")
