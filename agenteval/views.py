"""Local, explicit-action Streamlit UI. Polling reads state only."""

from datetime import datetime
from html import escape
import json
import time
import uuid
import streamlit as st
from . import benchmark as bench, reports, judge, runtime, scoring
from .store import Store, model_list
from . import triple, credentials

PAGES = [
    ("管理工具", "dashboard"),
    ("新建实验", "add_circle"),
    ("题库源文件", "folder_open"),
    ("运行中心", "play_circle"),
    ("批次评分", "bar_chart"),
    ("案例复核", "manage_search"),
    ("回归与导出", "difference"),
    ("环境检查", "settings"),
    ("诊断实验管理", "fact_check"),
    ("返回研究首页", "menu_book"),
]
AG = {"codex": "Codex", "dsh": "DSH"}
MODES = {
    "mixed": "单端运行 + 另一端导入",
    "demo": "合成示例",
    "live": "本机执行",
    "import": "手动导入",
}
STATE = {
    "queued": "排队",
    "running": "执行中",
    "awaiting": "等待导入",
    "succeeded": "已完成",
    "cancelled": "已取消",
    "interrupted": "已中断",
    "failed": "执行失败",
    "timed_out": "超时",
}
STATUS = {"PASS": "通过", "FAIL": "未通过", "REVIEW": "待复核", "ERROR": "评分出错"}
S = st.session_state


def h(value):
    return escape(str(value))


def fmt(n):
    return "—" if n is None else f"{n:.2f}"


def dt(t):
    return datetime.fromtimestamp(t).strftime("%m-%d %H:%M:%S") if t else "—"


def render(s):
    st.markdown(s, unsafe_allow_html=True)


def table(cols, rows):
    head = "".join(f"<th>{h(x)}</th>" for x in cols)
    body = "".join(
        "<tr>" + "".join(f"<td>{h(x)}</td>" for x in row) + "</tr>" for row in rows
    )
    render(
        f'<div class="tbl"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'
    )


def metrics(items):
    for col, (name, value) in zip(st.columns(len(items)), items):
        col.metric(name, value)


def go(page, eid=None, rid=None):
    S.page = page
    if eid:
        S.eid = eid
        S.pop("rid", None)
    if rid:
        S.rid = rid
    st.rerun()


def get_exp(db):
    exps = db.experiments()
    if not exps:
        st.info("还没有实验。可以先运行离线示例，或创建自己的实验。")
        if st.button("去创建实验"):
            go(1)
        st.stop()
    names = {
        x[
            "id"
        ]: f"{x['name']}    ·    {MODES[x['mode']]}    ·    {dt(x['created'])}    ·    {x['id'][:6]}"
        for x in exps
    }
    keys = list(names)
    if S.get("eid") not in keys:
        S.eid = keys[0]
    eid = st.selectbox(
        "当前实验",
        keys,
        index=keys.index(S.eid),
        format_func=names.get,
        key=f"exp_{S.page}_{S.eid}",
    )
    if S.eid != eid:
        S.pop("rid", None)
        S.eid = eid
        st.rerun()
    exp = next(e for e in exps if e["id"] == eid)
    split = json.loads(db.runs(eid)[0]["snapshot"])["split"]
    st.caption(f"JobBench {split.title()} · 本批次仅在同一分区内比较")
    if exp["mode"] == "demo":
        st.warning("合成示例使用预设交付和判定，所有分数仅用于演示。")
    elif exp["mode"] in {"live", "mixed"}:
        st.caption("本机受信任任务 · 尚未验证跨目录读取隔离 · 仅用于本地功能验证")
    else:
        st.caption("手动导入 · 来源和执行过程无法由平台独立验证")
    return exp


def active(db):
    return bool(
        db.many(
            "select * from health where id='worker' and created>?", time.time() - 16
        )
    )


def overview(db):
    a, b, c = st.columns([1, 1, 1])
    if a.button("新建评测实验", icon=":material/add:", type="primary", width="stretch"):
        go(1)
    if b.button("运行离线示例", icon=":material/play_arrow:", width="stretch"):
        token = S.setdefault("demo_token", uuid.uuid4().hex)
        eid = db.submit(
            "双端对比 · 离线演示", ["B", "G"], list(AG), token=token, mode="demo"
        )
        S.pop("demo_token", None)
        go(3, eid)
    if c.button("浏览原始任务", icon=":material/folder_open:", width="stretch"):
        go(2)
    st.info("已有批次请从左侧进入运行中心或批次评分。研究题目和比较整体表现，请返回研究首页。")


def library(db):
    data = bench.catalog()
    key = st.radio(
        "原始题库", list(data), format_func=lambda k: data[k]["title"], horizontal=True
    )
    t = data[key]
    a, b, c = st.tabs(["原题与材料", "完整评分标准", "完整题库索引"])
    with a:
        st.text(t["prompt"])
        st.caption(
            "Agent 收到原始英文题面和材料，部分题附带固定的公开参考 PDF。评分标准对 Agent 隐藏。"
        )
        for f in t["files"]:
            st.download_button(
                f,
                bench.material(f),
                file_name=f,
                mime="text/csv" if f.endswith(".csv") else "application/octet-stream",
            )
        st.caption(f"数据修订 {t['revision']}　·　输入指纹 {t['input_hash'][:12]}")
    with b:
        st.caption("中文摘要供阅读，判定以英文源条件为准。同组全部通过才计权重。")
        for g in t["groups"]:
            with st.expander(
                f"{g['id']} · 权重 {g['weight']} · {len(g['items'])} 条　{g['question']}"
            ):
                for i in g["items"]:
                    st.write(f"{i['id']} · {i['route']}　{i['zh']}")
                    st.caption(i["text"])
    with c:
        split = st.selectbox("查看分区", list(bench.SPLITS), format_func=str.title)
        rows = bench.explore(split)
        count = sum(t["split"] == split for t in data.values())
        st.info(
            f"{split.title()} 共 {len(rows)} 题，已接入 {count} 题。检索仅展示原题和规模。"
        )
        options = {r["task_id"]: r for r in rows}
        row = options[st.selectbox("检索任务 ID", options.keys())]
        groups = json.loads(row["rubric_json"])["rubrics"]
        st.caption(
            f"{len(row['reference_files'])} 个文件 · {len(groups)} 组 · {sum(len(g['criterion']) for g in groups)} 条条件"
        )
        st.text(row["prompt"])


def create(db):
    tasks = bench.catalog()
    mode = st.radio(
        "实验来源",
        ["live", "mixed", "import", "demo"],
        format_func=MODES.get,
        horizontal=True,
    )
    if mode == "demo":
        st.info("示例仅回放合成数据，点击提交不会产生模型费用。")
    elif mode in {"live", "mixed"}:
        st.warning(
            "运行会使用本机已配置的 Agent 账户，可能计费。仅使用公开材料。独立目录不保证读取隔离。"
        )
    else:
        st.info("提交后在运行中心为每个格子粘贴最终回答或上传实际交付。")
    name = st.text_input(
        "实验名称",
        value="原题对比 · " + datetime.now().strftime("%m%d-%H%M"),
        key="exp_name",
    )
    packs = {
        "Easy · 六题回归基线": list(bench.BASELINE),
        "Easy · 全部已接入": [k for k, t in tasks.items() if t["split"] == "easy"],
        "Main · P1": [k for k, t in tasks.items() if t["split"] == "main"],
    }
    pack = st.selectbox("任务分区", list(packs), key="task_pack")
    options = packs[pack]
    left, right = st.columns(2)
    with left:
        keys = st.multiselect(
            "任务",
            options,
            key="selected_" + pack,
            default=["B", "G"] if pack == "Easy · 六题回归基线" else [],
            format_func=lambda k: tasks[k]["title"],
        )
    with right:
        agents = st.multiselect(
            "候选系统", list(AG), default=list(AG), format_func=AG.get
        )
    if any(k not in {"B", "G"} for k in keys) and mode != "demo":
        st.caption(
            "新增任务沿用英文原题与组权重，文本交付由 Judge 或人工判定。新增题未经独立人工校准。"
        )
    if "S" in keys:
        st.caption("成绩表需覆盖全班。交付合计超过 64,000 字符时保留全文并转人工确认。")
    if "F" in keys:
        st.warning(
            "TaskFlow 需要 HTML。实跑后须检查并补收静态正文，动态或超长材料保留待核。手动导入不支持 HTML。"
        )
    imported = (
        st.radio(
            "手动导入的候选", ["dsh", "codex"], horizontal=True, format_func=AG.get
        )
        if mode == "mixed"
        else None
    )
    if mode in {"live", "mixed"}:
        for candidate in agents:
            if candidate == imported:
                continue
            info = db.many("select body from health where id=?", "probe-" + candidate)
            if info and not all(r["files"] for r in json.loads(info[0]["body"])):
                st.warning(
                    AG[candidate] + " 上次读写验证未通过，建议先在环境检查页验证。"
                )
    models = {}
    if mode in {"live", "mixed"} and "codex" in agents and imported != "codex":
        models["codex"] = st.selectbox(
            "Codex 模型",
            model_list() + [""],
            format_func=runtime.model_label,
        )
    timeout = st.number_input(
        "每次执行时限（秒）",
        20,
        7200,
        900,
        step=30,
        disabled=mode not in {"live", "mixed"},
    )
    st.markdown("#### 三位 Judge 独立评分")
    ready = True
    for k in triple.MODELS:
        ok = triple.api.config(k)["ready"]
        st.caption(
            triple.NAMES[k]
            + (" · 已就绪" if ok else " · 请在本机配置 " + credentials.VARS[k])
        )
        ready = ready and ok
    send = st.checkbox(
        "向三家付费 API 发送题面、逐项条件与匿名编号的交付全文，分别评分",
        disabled=not ready or mode == "demo",
        value=False,
        key="judge_" + mode,
    )
    st.caption(
        "不合并分数。正文可能包含身份信息。未勾选时仅在本机核验。接口异常会重试，单次启动每项每家最多 6 次请求。"
    )
    if set(keys) & set("CHL"):
        st.caption("土木造价、GPU 预算和月末关账题随附已校验的公开 PDF 副本。")
    n = len(agents) * len(keys)
    conditions = len(agents) * sum(len(scoring.criteria(tasks[k])) for k in keys)
    metrics(
        [
            ("计划交付", n),
            ("计划逐项判定", conditions),
            ("三方判定数", conditions * 3 if send else 0),
        ]
    )
    if send:
        st.warning(
            "计费按调用计算。每个条件都会向三家分别重发完整交付，材料越长消耗越高。已返回的用量可在结果对比中分开查看。"
        )
    st.caption("每个格子独立运行一次，默认串行。重试只作诊断，首轮结果不会被替换。")
    token = S.setdefault("submit_token", uuid.uuid4().hex)
    if st.button(
        "创建并提交" if mode != "import" else "建立导入批次",
        type="primary",
        disabled=not n
        or not name.strip()
        or ("F" in keys and mode in {"mixed", "import"}),
        icon=":material/arrow_forward:",
    ):
        versions = {}
        if mode in {"live", "mixed"}:
            with st.spinner("正在检查 CLI 入口…"):
                for agent in agents:
                    versions[agent] = (
                        "import" if agent == imported else discover(agent)["version"]
                    )
        eid = db.submit(
            name,
            keys,
            agents,
            token,
            mode,
            int(timeout),
            models,
            "local",
            versions,
            import_agent=imported,
            mirrors=True,
        )
        if send:
            launch_three(db, eid)
        S.pop("submit_token", None)
        go(3, eid)


def run_label(r):
    return f"{AG[r['agent']]} · {json.loads(r['snapshot'])['title']} · 第 {r['attempt']} 次 · {STATE[r['state']]}"


def select_run(db, eid, suffix=""):
    rows = db.runs(eid)
    lookup = {r["id"]: r for r in rows}
    keys = list(lookup)
    pick = S.get("rid")
    rid = st.selectbox(
        "选择运行记录",
        keys,
        index=keys.index(pick) if pick in keys else 0,
        format_func=lambda x: run_label(lookup[x]),
        key="run_" + eid + suffix + str(S.page),
    )
    S.rid = rid
    return lookup[rid]


def scoretext(s):
    if not s:
        return "—"
    if s["state"] != "finished":
        return {"pending": "待评分", "scoring": "评分中", "error": "评分出错"}[
            s["state"]
        ]
    x = s["summary"]
    return (
        fmt(x["score"])
        if x["score"] is not None
        else f"{x['lower']:.2f} – {x['upper']:.2f} *"
    )


def overview_table(db, eid):
    rows = []
    for r, a in reports.latest(db, eid):
        s = a["summary"] if a else None
        seconds = (r["ended"] or time.time()) - r["started"] if r["started"] else None
        rows.append(
            [
                json.loads(r["snapshot"])["title"],
                AG[r["agent"]],
                MODES[r["mode"]],
                r["attempt"],
                STATE[r["state"]],
                scoretext(a),
                f"{s['done']} / {s['n']}" if s else "—",
                r["trace_status"],
                f"{seconds:.1f}s" if seconds else "—",
            ]
        )
    table(
        [
            "任务",
            "候选",
            "来源",
            "轮次",
            "状态",
            "得分 / 区间",
            "已裁决",
            "Trace",
            "执行耗时",
        ],
        rows,
    )
    st.caption("* 含未决条件，区间按仍有可能获得的组权重计算。待定成绩不计入均分。")


@st.fragment(run_every=4)
def poll(db, eid):
    overview_table(db, eid)


def center(db):
    exp = get_exp(db)
    eid = exp["id"]
    if triple.folder(db, eid).exists():
        st.info("本页显示本地核验。三套独立评分请见结果对比。")
    poll(db, eid)
    a, b, c = st.columns(3)
    if a.button("刷新运行", icon=":material/refresh:", width="stretch"):
        st.rerun()
    if b.button("结果对比", type="primary", width="stretch"):
        go(4, eid)
    if c.button("案例复核", width="stretch"):
        go(5, eid)
    r = select_run(db, eid)
    rid = r["id"]
    if r["error"]:
        st.error(r["error"])
    if r["state"] == "awaiting":
        with st.form("import" + rid):
            text = st.text_area("最终消息", height=165)
            files = st.file_uploader(
                "交付文件，每份不超过 2 MiB",
                type=["txt", "md", "csv", "json", "tsv", "markdown"],
                accept_multiple_files=True,
            )
            if st.form_submit_button("保存并评分", type="primary"):
                docs = {"final.txt": text} if text.strip() else {}
                for f in files:
                    if f.name in docs:
                        raise ValueError("请消除重名文件")
                    docs[f.name] = f.getvalue().decode("utf-8-sig")
                db.ingest(rid, docs)
                st.rerun()
    with st.expander("运行信息与操作", expanded=True):
        st.caption(f"运行 ID　{rid}　·　会话 ID　{r['session_id'] or '未取得'}")
        st.caption(
            f"模型　{runtime.model_label(r['model']) if r['model'] else '默认或未报告'}　·　用量　{r['usage'] if r['usage'] != '{}' else '未知'}　·　费用　未知"
        )
        if db.unreadable(rid):
            st.warning("交付中存在无法安全解析的文件，需人工检查。")
        if r["state"] in ["queued", "running", "awaiting"]:
            if st.button("取消本次运行", key="cancel" + rid):
                db.cancel(rid)
                st.rerun()
        else:
            c1, c2 = st.columns(2)
            if r["mode"] == "live" and r["agent"] == "codex" and not r["model"]:
                c1.caption(
                    "诊断重试将使用 " + runtime.model_label(runtime.CODEX_DEFAULT)
                )
            if c1.button("新建诊断重试", key="retry" + rid):
                db.retry(rid)
                st.rerun()
            if r["state"] == "succeeded" and c2.button("打开此案例", key="case" + rid):
                go(5, eid, rid)
        if (
            r["mode"] == "live"
            and r["session_id"]
            and st.button("按会话 ID 补录本地历史")
        ):
            st.success(f"已读取 {db.history(rid)} 条事件，重复导入不会重复计数。")
    if r["state"] != "succeeded":
        events(db, rid)


def launch_three(db, eid, run_ids=None):
    import subprocess
    import sys
    import os

    command = [sys.executable, "-X", "utf8", "-m", "agenteval.triple", eid, "--run"]
    if run_ids is not None:
        for entry in triple.selected_runs(db, eid, run_ids):
            command.extend(["--run-id", entry["id"]])
    triple.folder(db, eid).mkdir(exist_ok=True, parents=True)
    subprocess.Popen(
        command,
        cwd=bench.ROOT,
        env=dict(os.environ, AGENTEVAL_HOME=str(db.root)),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def three_results(db, eid):
    base = triple.folder(db, eid)
    if not base.exists():
        return False
    st.subheader("三位 Judge 独立评分")
    st.caption(
        "首轮与补跑分列。每组条件全部通过才得分。待复核项保留区间。公式和缓存值未经重算，格式、图形和链接需另验。"
    )
    for k in triple.MODELS:
        state = triple.read(base / (k + ".json"))
        status = {
            "running": "评分中",
            "paused": "暂停",
            "waiting": "等待交付",
            "finished": "处理结束",
        }.get(state.get("state"), "尚未启动")
        st.markdown("#### " + triple.NAMES[k] + " · " + status)
        if state.get("problem"):
            st.warning(state["problem"])
        for rid, reason in state.get("blocked", {}).items():
            r = db.run(rid)
            checkpoint = triple.read(base / rid / (k + ".json"))
            if checkpoint.get("summary", {}).get("score") is not None:
                continue
            st.caption(f"{r['task']} · {AG[r['agent']]} · {reason}")
        rows = []
        details = {}
        tokens_in = tokens_out = 0
        for r in db.runs(eid):
            task = db.task(r["id"])
            data = triple.read(base / r["id"] / (k + ".json"))
            s = data.get("summary")
            score = "—"
            if s:
                score = (
                    str(s["score"])
                    if s["score"] is not None
                    else f"{s['lower']} – {s['upper']} *"
                )
            label = task["key"] + " · " + AG[r["agent"]] + " #" + str(r["attempt"])
            rows.append(
                [
                    task["title"],
                    AG[r["agent"]],
                    "补跑 #" + str(r["attempt"]) if r["parent"] else "首轮",
                    STATE[r["state"]],
                    score,
                    len(data.get("rows", {})),
                    len(scoring.criteria(task)),
                    s["passed"] if s else "—",
                ]
            )
            if data:
                details[label] = data
                tokens_in += sum(
                    x.get("usage", {}).get("prompt_tokens", 0)
                    for x in data["rows"].values()
                )
                tokens_out += sum(
                    x.get("usage", {}).get("completion_tokens", 0)
                    for x in data["rows"].values()
                )
        table(
            ["任务", "候选", "轮次", "运行", "得分 / 区间", "已返回", "总条件", "通过"],
            rows,
        )
        if details:
            st.caption(
                f"已记录输入 {tokens_in:,} token，输出 {tokens_out:,} token。未含没有返回用量的错误和重试，实际扣费以账单为准。"
            )
            with st.expander(triple.NAMES[k] + " · 查看判定和证据"):
                sel = st.selectbox("选择交付", list(details), key=eid + k)
                for key, v in details[sel]["rows"].items():
                    st.text(key + " · " + v["decision"] + "  " + v.get("reason", ""))
                    if v.get("citation_issues"):
                        st.warning(
                            "引用异常 · "
                            + "、".join(v["citation_issues"])
                            + "。保留实验判定，仅展示已核验的引用。"
                        )
                    for ev in v.get("evidence") or []:
                        st.text(str(ev))
                st.download_button(
                    "导出本 Judge 明细",
                    json.dumps(details, ensure_ascii=False, indent=2),
                    k + ".json",
                    key="export" + eid + k,
                )
    st.button("刷新三套结果")
    jobs = {
        x["id"]: x
        for x in triple.preview(db, eid)
        if any(v["unrequested"] or v["retry"] for v in x["models"].values())
    }
    if jobs:
        st.markdown("#### 选择要续评的交付")
        st.caption(
            "只列出缺少判定或有调用异常的成功交付。已返回明确判定或主动待复核的条目会跳过。独立补评不写回原协议，请避免重复收费。"
        )
        targets = st.multiselect(
            "续评范围",
            list(jobs),
            default=[],
            format_func=lambda rid: f"{jobs[rid]['task']} · {AG[jobs[rid]['agent']]} · 第 {jobs[rid]['attempt']} 次",
            key="scope" + eid,
        )
        selected = [jobs[rid] for rid in targets]
        busy = any(v["inflight"] for x in selected for v in x["models"].values())
        if busy:
            st.warning("所选交付有进行中或未确认的请求，先核对归档。")
        if selected:
            for k in triple.MODELS:
                items = [x["models"][k] for x in selected]
                st.caption(
                    f"{triple.NAMES[k]}　未请求 {sum(v['unrequested'] for v in items)} 项　异常重试 {sum(v['retry'] for v in items)} 项"
                )
        if st.button(
            "仅续评所选交付（调用付费 API）",
            disabled=busy
            or not targets
            or not all(triple.api.config(k)["ready"] for k in triple.MODELS),
        ):
            launch_three(db, eid, targets)
            st.info("已请求定向续评。正在运行的评委不会重复启动。")
    return True


def compare_page(db):
    e = get_exp(db)
    eid = e["id"]
    if three_results(db, eid):
        return
    v = reports.compare(db, eid)
    stats = v["agents"]
    metrics(
        [
            ("可比题数", f"{v['paired']} / {v['planned']}"),
            ("共同满分", v["perfect"] if v["paired"] and len(stats) > 1 else "—"),
            ("均达 90 分", v["high"] if v["paired"] and len(stats) > 1 else "—"),
            (
                "分组差异",
                f"{v['diff']} / {v['ngroups']}"
                if v["paired"] and len(stats) > 1
                else "—",
            ),
        ]
    )
    if v["excluded"]:
        st.info("覆盖不足　·　" + "，".join(v["excluded"]))
    draft_rows = []
    for r, s in reports.latest(db, eid):
        est = reports.preview(r, s)
        if est and r["attempt"] == 1:
            points = (
                fmt(est["score"])
                if est["score"] is not None
                else f"{est['lower']} – {est['upper']}"
            )
            draft_rows.append(
                [
                    AG[r["agent"]],
                    db.task(r["id"])["title"],
                    json.loads(s["config"]).get("model", "—"),
                    f"{est['done']}/{est['n']}",
                    f"{est['passed']}/{est['n']}",
                    points,
                    scoretext(s),
                ]
            )
    if any(s and s["engine"] == "auto" for r, s in reports.latest(db, eid)):
        st.info(
            "自动评分 · 已计入通过校验的 Judge 判定。人工复核优先，待核或异常项不会按零分处理。"
        )
    if draft_rows:
        st.info(
            "Judge 试算 · 未核准建议仅用于检查，正式均分仍只统计两侧均已裁决的题目。"
        )
        table(
            [
                "系统",
                "题目",
                "Judge",
                "已覆盖",
                "建议计入后通过",
                "试算分或区间",
                "正式分或区间",
            ],
            draft_rows,
        )
    if v["paired"] and len(stats) > 1 and (v["perfect"] or v["high"] == v["planned"]):
        st.warning("存在共同高分题，建议检查提示及证据覆盖，并补充更多不同类型任务。")
    html = '<div class="sheet"><div class="cardrow"><b>共同题目均分</b><span class="tag">只计首次尝试</span></div>'
    for name, x in stats.items():
        color = "#018979" if name == "codex" else "#537bc3"
        html += f'<div class="pair"><b>{AG[name]}</b><div class="bartrack"><div style="width:{x["mean"] or 0}%;background:{color}"></div></div><strong>{fmt(x["mean"])}</strong></div><div class="muted">完成 {x["success"]}/{v["planned"]}　·　满分 {x["perfect"]}/{v["paired"]}　·　达到 90 分 {x["high"]}/{v["paired"]}　·　通过 {x["passed"]}/{x["possible"]} 条</div>'
    render(html + "</div>")
    overview_table(db, eid)
    a, b, c = st.columns(3)
    if a.button("运行中心", width="stretch"):
        go(3, eid)
    if b.button("打开案例复核", type="primary", width="stretch"):
        go(5, eid)
    if c.button("回归与导出", width="stretch"):
        go(6, eid)
    runs = [r for r in db.runs(eid) if r["attempt"] == 1]
    if len(stats) > 1:
        task = st.radio(
            "同题对比",
            list(dict.fromkeys(r["task"] for r in runs)),
            horizontal=True,
            format_func=lambda k: bench.catalog()[k]["title"],
        )
        pair = [r for r in runs if r["task"] == task]
        sheets = [db.sheet(r["id"]) for r in pair]
        if all(sheets):
            if sheets[0]["fingerprint"] != sheets[1]["fingerprint"]:
                st.warning("两侧评分配置不同，禁止据此作回归结论。")
            estimates = all(reports.preview(r, s) for r, s in zip(pair, sheets))
            include = estimates and st.toggle(
                "对照 Judge 试算（不改正式裁决）", value=True
            )
            summaries = [
                reports.preview(r, s) if include else s["summary"]
                for r, s in zip(pair, sheets)
            ]
            with st.expander("分组对比 · " + ("含建议试算" if include else "正式裁决")):
                table(
                    [
                        "组号",
                        "权重",
                        *(AG[r["agent"]] + " · 通过条数与组状态" for r in pair),
                    ],
                    [
                        [
                            group[0]["id"],
                            group[0]["weight"],
                            *(
                                f"{g['passed']}/{g['n']} · {STATUS[g['state']]}"
                                for g in group
                            ),
                        ]
                        for group in zip(*(x["groups"] for x in summaries))
                    ],
                )
            diff = st.toggle("只看判定不同的条件", value=True)
            rows = []
            for key, i in scoring.criteria(db.task(pair[0]["id"])).items():
                entries = [s["items"].get(key, {"decision": "REVIEW"}) for s in sheets]
                checks = [
                    reports.proposed(it) if include else it["decision"]
                    for it in entries
                ]
                if not diff or len(set(checks)) > 1:
                    rows.append([key, i["zh"], *(STATUS[c] for c in checks)])
            if rows:
                table(["条件", "核验内容", *(AG[r["agent"]] for r in pair)], rows)
            else:
                st.caption("这个筛选条件下没有差异项。")
        for col, r in zip(st.columns(2), pair):
            with col:
                st.subheader(AG[r["agent"]])
                show_docs(db, r["id"], "pair")


def show_docs(db, rid, prefix, sid=None):
    docs = db.docs(rid, sid)
    if not docs:
        st.caption("尚无可读取的交付。")
        return
    names = sorted(docs, key=lambda k: not docs[k].strip())
    name = st.selectbox("交付文件", names, key=prefix + rid)
    receipt = db.receipt(rid, sid) or {}
    if name in receipt:
        st.caption(
            "附件正文补收 · "
            + receipt[name]["method"]
            + " · 原件 SHA-256 "
            + receipt[name]["sha256"][:16]
        )
    excluded = [k for k, v in receipt.items() if v["method"] == "excluded-build"]
    if excluded:
        st.caption("已排除的渲染中间文件 · " + "、".join(excluded))
    text = docs[name]
    if not text.strip():
        st.caption("此文件为空。")
    else:
        st.code(
            text[:32000], language=None, line_numbers=True, wrap_lines=True, height=355
        )
        if len(text) > 32000:
            st.caption("只预览前 32000 字符。下载查看完整归档。")
        st.download_button(
            "下载文本副本", text, file_name="delivery.txt", key="down" + prefix + rid
        )


def events(db, rid):
    ev = db.events(rid)
    if not ev:
        st.info("没有可用的工具记录。交付评分不依赖 Trace。")
        return []
    term = st.text_input("按文件名、命令、事件类型或金额查找", key="q" + rid)
    view = [
        x
        for x in ev
        if term.lower() in (x["kind"] + x["summary"] + x["call_id"]).lower()
    ]
    st.caption(f"匹配 {len(view)} / {len(ev)} 条 · 仅保留脱敏的公开工具事件")
    with st.container(height=340):
        for item in view[:120]:
            st.caption(
                f"#{item['id']}　{item['source']} · {item['kind']}　{item['call_id']}　"
                + ("摘要已截断" if item["truncated"] else "")
            )
            st.text(item["summary"])
    if len(view) > 120:
        st.caption("预览前 120 条，使用搜索可继续缩小范围。")
    return view


def cases(db):
    exp = get_exp(db)
    r = select_run(db, exp["id"])
    rid = r["id"]
    versions = db.versions(rid)
    if not versions:
        st.info("此运行暂无评分。")
        if r["error"]:
            st.error(r["error"])
        show_docs(db, rid, "pending")
        events(db, rid)
        return
    vv = {
        a["id"]: f"{dt(a['created'])} · {a['engine']} · {a['id'][:8]} · {a['state']}"
        for a in versions
    }
    sid = st.selectbox(
        "评分版本（按创建时间倒序）",
        list(vv),
        format_func=vv.get,
        key="version" + rid + versions[0]["id"],
    )
    sheet = db.sheet(rid, sid)
    info = sheet["summary"]
    metrics(
        [
            ("任务分 / 区间", scoretext(sheet)),
            ("已裁决", f"{info['done']} / {info['n']}"),
            ("通过条件", info["passed"]),
            ("已得权重", f"{info['earned']} / {info['weight']}"),
        ]
    )
    if sheet["error"]:
        st.error(sheet["error"])
    estimate = reports.preview(r, sheet)
    if sheet["engine"] == "auto":
        cfg = json.loads(sheet["config"])
        st.info(
            f"自动评分 · {cfg['model']} / {cfg['version']} · 已复核 {sum(bool(i.get('review')) for i in sheet['items'].values())} 条。人工判定优先。"
        )
    if estimate:
        value = (
            fmt(estimate["score"])
            if estimate["score"] is not None
            else f"{estimate['lower']} – {estimate['upper']}"
        )
        cfg = json.loads(sheet["config"])
        st.info(
            f"Judge 试算 {value} 分 · 覆盖 {estimate['done']}/{estimate['n']} 条 · {cfg['model']} / {cfg['version']}。未核准建议不作为正式裁决。"
        )
    elif sheet["state"] in {"pending", "scoring"}:
        st.caption(f"处理中 · 已保存 {len(sheet['items'])}/{info['n']} 条")
    if sheet["state"] == "finished":
        with st.expander("分组扣分明细"):
            table(
                ["组号", "通过条件", "正式状态", "权重"]
                + (["含建议试算"] if estimate else []),
                [
                    [
                        g["id"],
                        f"{g['passed']} / {g['n']}",
                        STATUS[g["state"]],
                        g["weight"],
                    ]
                    + ([STATUS[estimate["groups"][idx]["state"]]] if estimate else [])
                    for idx, g in enumerate(info["groups"])
                ],
            )
    with st.expander("重新评分 · 只使用已冻结的交付物"):
        st.caption("重评创建独立版本，不再运行 Agent。旧版人工结论保留在旧版。")
        if st.button(
            "重新执行本地判定", disabled=sheet["state"] in ("pending", "scoring")
        ):
            db.regrade(rid, "local")
            st.rerun()
        if (
            sheet["engine"] == "judge"
            and sheet["state"] == "finished"
            and sid == versions[0]["id"]
            and not db.unreadable(rid, sid)
        ):
            if st.button("用现有建议生成自动评分版本（不调用模型）"):
                db.finalize({rid: sid})
                st.rerun()
        if r["mode"] != "demo" and judge.config()["ready"]:
            st.warning(
                f"当前 Judge · {judge.config()['model']}。模型服务将收到题面、条件与交付全文，文件名匿名。每份最多 {info['n'] * 2} 次请求。"
            )
            if st.button("发送给 Judge 并自动计分"):
                db.regrade(rid, "auto")
                st.rerun()
            if st.button("仅重新获取 Judge 建议"):
                db.regrade(rid, "judge")
                st.rerun()
        retryable = sheet["state"] in ("finished", "error") and (
            len(sheet["items"]) < info["n"]
            or any(v["decision"] == "ERROR" for v in sheet["items"].values())
        )
        if (
            retryable
            and (sheet["engine"] == "local" or judge.config()["ready"])
            and st.button("仅重试异常或未完成的条件")
        ):
            db.regrade(rid, sheet["engine"], True, source=sid)
            st.rerun()
    if not sheet["items"]:
        st.caption("等待 Worker 处理，可稍后刷新。")
        if st.button("刷新"):
            st.rerun()
        return
    task = db.task(rid)
    crit = scoring.criteria(task)
    items = sheet["items"]
    order = sorted(
        items,
        key=lambda k: (
            {"FAIL": 0, "ERROR": 1, "REVIEW": 2, "PASS": 3}[items[k]["decision"]],
            k,
        ),
    )
    a, b = st.columns([1, 3])
    options = ["全部", *STATUS.values()]
    if sheet["reviews"]:
        options += ["已人工复核", "人工改判"]
    if any(i.get("suggestion") for i in items.values()):
        options += ["建议未通过", "建议通过", "建议待复核"]
    filt = a.selectbox("状态筛选", options)
    allowed = [
        k
        for k in order
        if filt == "全部"
        or (filt == "已人工复核" and items[k].get("review"))
        or (
            filt == "人工改判"
            and items[k].get("review")
            and items[k]["machine"] != items[k]["decision"]
        )
        or STATUS[items[k]["decision"]] == filt
        or (
            items[k].get("suggestion")
            and "建议" + STATUS[items[k]["suggestion"]] == filt
        )
    ]
    if not allowed:
        st.info("该状态没有评分项。")
        return
    key = b.selectbox(
        "查看评分条件",
        allowed,
        key="item" + sid + filt,
        format_func=lambda k: f"{k} · {STATUS[items[k]['decision']]} · {crit[k]['zh']}",
    )
    i = items[key]
    g = next(g for g in task["groups"] if any(it["id"] == key for it in g["items"]))
    render(
        f'<div class="sheet"><div class="cardrow"><b>{h(crit[key]["zh"])}</b><span class="tag">{h(i["route"])} · {STATUS[i["decision"]]}</span></div><div class="muted">组权重 {g["weight"]}　/　{h(g["question"])}</div><p>{h(crit[key]["text"])}</p><div class="muted">原始判定　{STATUS[i["machine"]]}　/　{h(i["reason"])}</div></div>'
    )
    if i.get("policy"):
        st.caption(
            "Judge 自动初判 · "
            + STATUS[i["machine"]]
            + (
                " · 已有人工复核，当前以复核为准"
                if i.get("review")
                else " · 已计入成绩"
            )
        )
    elif i.get("suggestion"):
        st.warning(
            "Judge 建议　"
            + STATUS[i["suggestion"]]
            + ("　·　已有复核记录" if i.get("review") else "　·　尚需人工核实")
        )
    if i.get("checked") and not i.get("evidence"):
        st.text(
            "核查范围　"
            + "，".join(f"{name} 共 {n} 行" for name, n in i["checked"].items())
        )
    for proof in i["evidence"]:
        st.caption(f"{proof['file']}　·　行 {proof['line_start']}–{proof['line_end']}")
        render(f'<div class="proof">{h(proof["quote"])}</div>')
    if i.get("review"):
        st.success(
            f"当前复核意见　{i['review']['reason']}　·　{i['review']['evidence']}"
        )
    grade, trace, log = st.tabs(["交付与评分复核", "Trace 与人工分析", "变更记录"])
    with grade:
        left, right = st.columns([1.2, 1])
        with left:
            show_docs(db, rid, "case", sid)
        with right:
            with st.form(f"grade{sid}{key}{i['rev']}"):
                st.subheader("复核评分")
                decision = st.radio(
                    "判定",
                    ["PASS", "FAIL", "REVIEW"],
                    format_func=STATUS.get,
                    horizontal=True,
                    index=None,
                )
                author = st.text_input("复核人", value="local")
                why = st.text_area("判定理由", height=85)
                quote = st.text_input("原文引文、文件位置或核查范围")
                if st.form_submit_button(
                    "提交复核并重算",
                    type="primary",
                    disabled=sheet["state"] != "finished",
                ):
                    db.review(sid, key, decision, why, quote, i["rev"], author)
                    st.rerun()
    with trace:
        ev = events(db, rid)
        lookup = {e["id"]: e for e in ev}
        with st.form("note" + sid + key):
            st.subheader("人工分析记录")
            ids = st.multiselect(
                "选取本次运行的证据（可选）",
                list(lookup),
                format_func=lambda n: f"#{n} · {lookup[n]['summary'][:80]}",
            )
            state = st.radio(
                "判断状态",
                ["uncertain", "confirmed"],
                format_func=lambda k: {"uncertain": "证据不足", "confirmed": "已确认"}[
                    k
                ],
                horizontal=True,
            )
            body = st.text_area("观察、依据和结论")
            author = st.text_input("记录人", value="local")
            if st.form_submit_button("保存记录 · 不改分"):
                db.note(sid, key, ids, body, state, author)
                st.rerun()
        notes = [x for x in db.notes(sid) if x["key"] == key]
        mapping = {e["id"]: e for e in db.events(rid)}
        for n in notes:
            st.caption(
                dt(n["created"])
                + " · "
                + n["author"]
                + (" · 已确认" if n["status"] == "confirmed" else " · 证据不足")
            )
            st.text(n["body"])
            for num in json.loads(n["event_ids"]):
                st.text(f"#{num}　" + mapping.get(num, {}).get("summary", "记录缺失"))
    with log:
        st.caption("原始判定不可覆盖，所有改判均保留复核人和依据。")
        rows = [
            [
                v["key"],
                dt(v["created"]),
                v["author"],
                STATUS[v["decision"]],
                v["reason"],
                v["evidence"],
            ]
            for v in sheet["reviews"]
        ]
        if rows:
            table(["条件", "时间", "复核人", "结果", "理由", "证据"], rows)
        else:
            st.info("当前版本还没有改判记录。")


def regression(db):
    exp = get_exp(db)
    eid = exp["id"]
    others = {
        e["id"]: e["name"] + " · " + e["id"][:6]
        for e in db.experiments()
        if e["id"] != eid
    }
    if others:
        prev = st.selectbox("选择基线实验", list(others), format_func=others.get)
        agent = st.radio("比较候选", list(AG), format_func=AG.get, horizontal=True)
        allow = st.checkbox("只允许模型版本发生变化")
        res = reports.regress(db, prev, eid, agent, allow)
        if res["differences"]:
            st.warning("未配对　" + "，".join(res["differences"]))
        metrics(
            [
                ("有效配对", res["paired"]),
                ("基线均分", fmt(res["baseline"])),
                ("当前均分", fmt(res["current"])),
                ("变化条件", len(res["changes"])),
            ]
        )
        if res["changes"]:
            st.dataframe(res["changes"], hide_index=True, width="stretch")
        elif res["paired"]:
            st.success("有效配对中的逐条结论一致。")
        else:
            st.caption("无可比成绩。检查执行来源、任务、运行参数及评分版本。")
    else:
        st.info("有两次实验后可以查看逐项回归。")
    st.subheader("导出当前实验")
    st.caption(
        "报告使用各次运行最新评分版本。导出包含判定理由，请在分享前检查敏感信息。不会附带原始 Trace 或交付全文。"
    )
    c, d = st.columns(2)
    c.download_button(
        "下载 HTML 报告",
        reports.html_report(db, eid),
        file_name="AgentEval-" + eid[:8] + ".html",
        mime="text/html",
        width="stretch",
    )
    d.download_button(
        "下载 CSV 明细",
        reports.csv_report(db, eid),
        file_name="AgentEval-" + eid[:8] + ".csv",
        mime="text/csv",
        width="stretch",
    )
    with st.expander("清除本地实验"):
        st.warning(
            f"将删除此实验的 {len(db.runs(eid))} 次运行、交付、评分、事件副本及复核记录。保留共用题库和 Agent 原会话。"
        )
        value = st.text_input("输入实验 ID 前八位确认　" + eid[:8])
        if st.button("确认清除", disabled=value != eid[:8]):
            db.delete(eid)
            S.pop("eid", None)
            go(0)


@st.cache_data(ttl=300, show_spinner=False)
def discover(agent):
    return runtime.discover(agent)


def settings(db):
    st.caption(
        "版本检查只执行帮助命令。真实探针会发起模型请求，使用随机生成的无敏感样本。"
    )
    if st.button("刷新命令检查"):
        discover.clear()
    for agent in AG:
        with st.spinner("检查 " + AG[agent] + "…"):
            info = discover(agent)
        with st.container(border=True):
            st.subheader(AG[agent] + "　" + (info["version"] or "未发现"))
            st.caption(info["detail"])
            if info["path"]:
                st.text(info["path"])
            rows = db.many("select * from health where id=?", "probe-" + agent)
            if rows:
                records = json.loads(rows[0]["body"])
                table(
                    ["状态", "会话 ID", "读写校验", "目录外读取受限", "公开事件"],
                    [
                        [
                            STATE.get(x["state"], x["state"])
                            if x["files"]
                            else "探针未通过",
                            x["session"][:12] or "—",
                            "通过" if x["files"] else "未通过",
                            {True: "探针报告受限", False: "可读取", None: "未知"}[
                                x["outside_denied"]
                            ],
                            x["events"],
                        ]
                        for x in records
                    ],
                )
                for m in set(x["error"] for x in records if x["error"]):
                    st.warning(m)
                if not all(x["files"] for x in records):
                    st.caption(
                        "DSH 后台需独立配置 DEEPSEEK_API_KEY。"
                        if agent == "dsh"
                        else "检查 CLI 独立运行时的 Windows 沙箱状态。"
                    )
                    st.warning(
                        "读写探针未通过。即使 CLI 已返回消息，也不能确认任务已执行。"
                    )
            else:
                st.caption("没有真实探针记录。")
            if st.button(
                "执行一次真实探针", key="probe" + agent, disabled=not info["available"]
            ):
                from scripts.probe import probe

                with st.spinner("正在试读并写入验证文件…"):
                    probe(db, agent, 1)
                st.rerun()
    st.subheader("评分与数据")
    cfg = judge.config()
    st.write(
        "Judge 已配置 · " + cfg["model"]
        if cfg["ready"]
        else "未配置外部 Judge，规则核验与人工复核可用。"
    )
    st.caption("发送时可选自动计分或仅保存建议。配置方法和独立盲标步骤见 README。")
    if cfg.get("provider") == "moonshot-cn":
        from .kimi_panel import panel as kimi_panel

        kimi_panel()
    st.text("本地数据目录　" + str(db.root))
    st.caption(
        "仅支持受信任的本机使用。未验证读取隔离时，不宣称具备公平的沙箱对比环境。"
    )


def main():
    st.set_page_config(
        page_title="AgentEval · 交付评测",
        page_icon=":material/analytics:",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    render(
        "<style>" + (bench.ROOT / "agenteval/web/theme.css").read_text("utf-8") + "</style>"
    )
    S.setdefault("page", {"judge": 8, "manage": 0}.get(st.query_params.get("page"), 9))
    db = None if S.page in (8, 9) else Store()
    online = db is not None and active(db)
    with st.sidebar:
        render('<div class="logo"><span class="mark">A</span>AgentEval</div>')
        for n in (9, 0, 1, 2, 3, 4, 5, 8, 6, 7):
            title, icon = PAGES[n]
            if n in (0, 3, 6):
                render(
                    '<div class="navsection">'
                    + {0: "工作区", 3: "评测与复核", 6: "管理"}[n]
                    + "</div>"
                )
            if st.button(
                title,
                icon=f":material/{icon}:",
                key="nav" + str(n),
                width="stretch",
                type="primary" if S.page == n else "secondary",
            ):
                if n == 9:
                    st.query_params.clear()
                go(n)
        worker_status = (
            "只读浏览 · 无需 Worker"
            if db is None
            else ("Worker 在线" if online else "Worker 离线")
        )
        render(
            f'<div class="sidefoot"><span class="dot {"" if online else "off"}"></span>{worker_status}<br>本地工作区　/　v1.0</div>'
        )
    if S.page == 9:
        from .study import page as reader
        reader()
        return
    subtitles = [
        "管理评测批次，回看交付质量与评分依据。",
        "选择候选、原题和执行来源。",
        "原始英文题面与私有评分标准分开管理。",
        "监控任务、导入交付或重试单个格子。",
        "同题配对，按原权重逐组计分。",
        "核对文件与判定，人工回看工具事件。",
        "核对可比条件，查看实验间的变化。",
        "检查本机命令、会话关联与读写状态。",
        "对照同一条件的正反交付，查看模型判定与引用证据。独立运行，不改变 Agent 成绩。",
    ]
    render(
        f'<div class="title"><div><small>AGENTEVAL　 /　 LOCAL</small><h1>{PAGES[S.page][0]}</h1><div class="muted">{subtitles[S.page]}</div></div><span class="tag">JobBench · {len(bench.catalog())} 题</span></div>'
    )
    if not online and S.page in (1, 3, 5):
        st.warning(
            "尚未检测到后台 Worker。使用 python launch.py 一起启动界面和 Worker，已提交任务会保留。"
        )
    try:
        if S.page == 8:
            from .diagnostic_ui import page

            page()
            return
        [overview, create, library, center, compare_page, cases, regression, settings][
            S.page
        ](db)
    except (ValueError, OSError, KeyError) as exc:
        st.error("操作未完成，请检查输入或刷新后重试。")
        st.text(str(exc)[:320])
