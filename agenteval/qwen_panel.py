"""Local manual entry point. No inferred consent from page views or query strings."""

import subprocess
import sys

import streamlit as st
from agenteval import benchmark, judge
from scripts.qwen_audit import ROOT, load


def panel():
    cfg = judge.config()
    if cfg.get("provider") != "qwen-beijing" or not all(
        (ROOT / f).is_file() for f in ("plan.json", "original.jsonl")
    ):
        return
    with st.sidebar:
        st.markdown("**千问校准与历史对照**")
        st.caption(
            "北京 qwen-plus · 24 条两轮独立校准，再核对 18 份交付的 531 项。向百炼发送原题、判据和匿名文件正文，按量计费。原评分保留。"
        )
        path = ROOT / "status.json"
        status = load(path) if path.exists() else {}
        if status.get("state") == "finished":
            metrics = load(ROOT / "screen.json")
            hits = metrics["hits"]
            st.caption(
                f"历史对照已结束 · {status['done']} 项已处理，正式成绩保持不变。"
            )
            st.caption(
                f"原始盲标命中 {hits[0]}/24、{hits[1]}/24 · 两轮一致 {metrics['agreement']}/24"
            )
            if not metrics["passed"]:
                st.warning("未通过小样本筛查。建议仅用作复核参考。")
            return
        if status:
            stage = {
                "round1": "校准第一轮",
                "round2": "校准第二轮",
                "replay": "历史交付",
            }.get(status.get("phase"), "校验")
            state = {
                "running": "执行中",
                "complete": "阶段结束",
                "paused": "已暂停",
                "error": "执行异常",
            }.get(status["state"], "待检查")
            st.caption(
                f"{stage} · {status.get('done', 0)} / {status.get('total', 0)} · {state}"
            )
        if not cfg["ready"]:
            st.warning("千问密钥未配置")
        elif st.button("启动或继续千问对照", key="qwen_audit_submit", type="primary"):
            subprocess.Popen(
                [sys.executable, "-m", "scripts.qwen_audit"],
                cwd=benchmark.ROOT,
                creationflags=subprocess.CREATE_NO_WINDOW,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            st.success("已提交。可刷新查看进度。")
