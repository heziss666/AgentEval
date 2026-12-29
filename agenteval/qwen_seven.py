"""Independent historical sample, isolated from the original audit."""

import subprocess
import sys

import streamlit as st
from agenteval import benchmark, judge
from scripts.qwen_audit import ROOT, load


def seven_panel():
    folder = ROOT / "seven"
    if (
        not (folder / "sample.json").is_file()
        or judge.config().get("provider") != "qwen-beijing"
    ):
        return
    with st.sidebar:
        st.markdown("**后七题 · 千问双轮校准**")
        status = (
            load(folder / "status.json") if (folder / "status.json").exists() else {}
        )
        if status.get("state") == "finished":
            st.caption("已处理 27 条 × 2 轮。未改动历史评分。")
            return
        st.caption(
            "北京 qwen-plus · 仅发送匿名交付、原题与判据。两轮共 54 项，异常最多再试一次，按量计费。"
        )
        if status:
            st.caption(
                f"{status.get('phase', '')} · {status.get('done', 0)} / 27 · {status['state']}"
            )
        if judge.config()["ready"] and st.button(
            "启动或继续七题双轮校准", key="qwen_seven_start"
        ):
            subprocess.Popen(
                [sys.executable, "-m", "scripts.qwen_audit", "--seven"],
                cwd=benchmark.ROOT,
                creationflags=subprocess.CREATE_NO_WINDOW,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            st.success("已提交七题校准。刷新可查看进度。")
