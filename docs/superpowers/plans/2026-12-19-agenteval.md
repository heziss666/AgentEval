# AgentEval Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 从一个本地网页发起两道 JobBench 原题，保留 Codex、DSH 的独立交付和可复核的逐条分数，能借公开事件排查失分并在不重跑 Agent 的前提下重评。

**Architecture:** Streamlit 负责界面与提交，单进程 Worker 领取 SQLite 队列任务。两个 CLI 适配器只接收公开材料，评分器只接收冻结交付和本题评分包。评测人员从失分项打开本次 Trace，自行查看、选择事件并填写分析记录。

**Tech Stack:** Python 3.11+，Streamlit、SQLite 3.35+、Pydantic 2、PyArrow、httpx、pywin32、zstandard、pytest，固定版本 agent-eval-suite。

**Spec:** [AgentEval 设计评审稿](../specs/2026-12-19-agenteval-design.md)

## Global Constraints

- 当前仅为计划。以下路径相对于未来独立的 AgentEval 仓库。任务中的命令在开发时运行。本次没有创建平台、启动真实任务或提交代码。
- 仅本机单用户。命令固定白名单、参数数组、独立工作目录。严禁共享评分库、在 UI 输入任意命令、泄露凭据、保存隐藏推理或自动跳过授权。
- 数据固定 JobBench Easy 原题子集 v0.2。B 取全部 9 组，G 取全部 11 组，每题 28 条。9 条优先用规则核对，47 条优先走 Judge 或人工。按源组计分。
- 每端每题默认 1 次，串行，900 秒超时。每条语义请求 60 秒，最多 2 次尝试，未通过独立校准先人工确认。诊断重跑保留首次记录。
- 只评最终回答及实际交付文件。不得要求额外的 JSON、固定文件名或指定计算指标。Trace 缺失不改分，Badcase 由人分析。Trace 与分析记录均不得提交给模型。
- 所有默认测试使用临时目录、模拟 CLI 和模拟 HTTP。真实探针、在线 Judge 与正式运行各有显式独立入口。上游保持原 MIT 署名，公开代码不附带用户会话或真实令牌。

---

## 文件地图和里程碑

下列三段能分别验收。A 产出双端能力报告及离线导入路径，B 形成首周可演示版本，C 补足历史对比和可靠性。先读设计稿 §05 的判定表和 §11 的 A1～A12。每项代码框是该项首先锁定的可运行核心行为，其后的集成检查全部完成才可勾选整项。示例函数使用扁平包 `agenteval/`，便于从仓库根目录执行测试。使用绝对导入，不在网页加载时创建运行。

| 目录或文件 | 职责 | 对应任务 |
|---|---|---|
| pyproject.toml、agenteval/__init__.py、.gitignore、NOTICE.md、scripts/probe.py | 依赖与许可、运行入口自检、受控探针 | 01～02 |
| agenteval/adapters.py、process.py、recovery.py | 两端事件、启动、停止及超时 | 01～02、12 |
| datasets/manifest.json、scripts/prepare.py、agenteval/benchmark.py、bridge.py | 固定数据、可见任务与私有条件、上游集成 | 03 |
| agenteval/schema.sql、store.py、worker.py、artifacts.py | 队列、原子收件、独立评分任务和恢复 | 04～05、12 |
| agenteval/rules.py、scoring.py、review.py、judge.py | 确定性判定、组分、语义意见与人工版本 | 06～09 |
| agenteval/events.py、history.py | 公开事件、人工证据选择与历史补录 | 10～11、13 |
| app.py、agenteval/views.py、compare.py、export.py | 网页操作、同题比较、导出和清理 | 11、15 |
| agenteval/calibration.py、scripts/calibrate.py、agenteval/acceptance.py、tests/、README.md、docs/acceptance.md | 校准、离线回归、使用说明、真实测试记录 | 14～16 |

**执行约定**　每个测试文件先在顶部从接口所在模块导入被测函数。生成的函数与集成行为分步测试，失败时先定位再继续。步骤中的 Git 命令只用于新项目，提交前检查 staged diff，禁止为这份计划修改其他仓库。下表的哈希来自本次样本，若上游修订与本地样本哈希不符，先查明差别并更新数据版本。

```text
0cae350c6df420bc26beceb1c24071b52c02af11221ca5a4c3ee82ccad2bde70  easy.parquet
feb22fbe3a2482760b616f504eab8e67afa4c2d2e7176621d57308f4bb7dbe2f  bank-flower-rose.csv
b7de52baeaaae5eec74e2654e1fb0559449a85c2e87c369fe5c57ce2043e74ed  ledger-flower-rose.csv
80644ee1a2ea74c7de6c0d5124f7db3c05046333eb757cd103ab92b266d3c2ff  TCA_All_Approved_Grants_FY24.csv
17c0724bb31435efb7125784019df4b878b74f2a73bae7726dcec7bbfdab5cff  TCA_All_Approved_Grants_FY25.csv
```

## A · 环境与执行验证

### 01　识别 CLI 和本次会话

**文件**　`agenteval/adapters.py`、`pyproject.toml`、`agenteval/__init__.py`、`.gitignore`、`NOTICE.md`、`tests/test_adapters.py`

**输入**　本机固定命令、首个事件字典，设计 §02、§06

**输出接口**　`session_key(agent: str, row: dict) -> str | None`

- [ ] 先在 `tests/test_adapters.py` 写下面的失败测试。

```python
from agenteval.adapters import session_key

def test_session_key():
    assert session_key("dsh", {"type":"session","sessionId":"s"}) == "s"
    assert session_key("codex", {"type":"thread.started","thread_id":"t"}) == "t"
    assert session_key("codex", {"type":"item.completed","id":"x"}) is None
```

- [ ] 执行 `python -m pytest tests/test_adapters.py -q`。预期尚无法导入 `session_key`。
- [ ] 在 `agenteval/adapters.py` 实现最小行为。

```python
def session_key(agent: str, row: dict) -> str | None:
    kind, key = {"codex": ("thread.started","thread_id"),
                 "dsh": ("session","sessionId")}[agent]
    value = row.get(key)
    if row.get("type") == kind and isinstance(value, str) and value.strip():
        return value.strip()
    return None
```

- [ ] 重新执行 `python -m pytest tests/test_adapters.py -q`，预期核心测试通过。
- [ ] 为项目创建 Python 包和 pyproject.toml，锁依赖并记录上游 commit c08870c8cc984cfab9a4769798c1f334c43e7d37，运行 python -m pip install -e ".[test]"。保留 MIT 声明，忽略 data/、.env、原始会话和本机绝对路径配置。
- [ ] 按 §06 的命令检查版本与帮助。记录实际路径与版本。DSH 不在 PATH 时检查本机配置的 Node 前缀，无授权只标为帮助可用。
- [ ] 为错误类型、空 ID、同一运行出现两个相互冲突的主 ID、DSH cwd 不符各建一个事件样本。拒绝把时间最近的会话当成匹配。
- [ ] 运行 `python -m pytest -q`，确认无离线回归。核对本项集成检查后单独提交。

```powershell
git add -- agenteval/adapters.py pyproject.toml agenteval/__init__.py .gitignore NOTICE.md tests/test_adapters.py
git diff --cached --check
git commit -m "AgentEval 01 识别 CLI 和本次会话"
```


### 02　真实读写探针与终态保护

**文件**　`agenteval/process.py`、`scripts/probe.py`、`tests/test_process.py`

**输入**　session_key(agent, row)，两个独立临时目录

**输出接口**　`outcome(code: int, ended: bool, fatal: bool, timed_out: bool) -> str`

- [ ] 先在 `tests/test_process.py` 写下面的失败测试。

```python
from agenteval.process import outcome

def test_outcome():
    assert outcome(0, True, True, False) == "failed"
    assert outcome(0, False, False, False) == "interrupted"
    assert outcome(0, True, False, True) == "timed_out"
    assert outcome(0, True, False, False) == "succeeded"
```

- [ ] 执行 `python -m pytest tests/test_process.py -q`。预期尚无法导入 `outcome`。
- [ ] 在 `agenteval/process.py` 实现最小行为。

```python
def outcome(code: int, ended: bool, fatal: bool, timed_out: bool) -> str:
    if timed_out:
        return "timed_out"
    if code != 0 or fatal:
        return "failed"
    return "succeeded" if ended else "interrupted"
```

- [ ] 重新执行 `python -m pytest tests/test_process.py -q`，预期核心测试通过。
- [ ] 固定参数列表、cwd、stdin、环境白名单与超时。分别排空 stdout 和 stderr，事件边读边筛，敏感输出不可落盘。进程树优先由 Job Object 接管，绑定失败中止自动执行。
- [ ] 只在独立环境探针中编写读写提示，让 Agent 从 input/probe.csv 读唯一 token，在 output/result.json 写相同 token，并生成 output/report.md。验证两轮标记、目录与会话互异。只用无敏感哨兵验证跨目录读取限制。
- [ ] 以模拟进程复现 final 后错误、非零退出、超时和工具审批等待。ended 只来自可信成功终态。DSH 按实测 turn_end.reason 建成功白名单，未知原因进入 interrupted。
- [ ] 真实环境可用时分别运行 python -m scripts.probe --agent codex --repeat 2 和 python -m scripts.probe --agent dsh --repeat 2。记录登录、写文件、会话、隔离四项独立结论。没有授权时只实现导入路径，不伪造通过。
- [ ] 运行 `python -m pytest -q`，确认无离线回归。核对本项集成检查后单独提交。

```powershell
git add -- agenteval/process.py scripts/probe.py tests/test_process.py
git diff --cached --check
git commit -m "AgentEval 02 真实读写探针与终态保护"
```


## B · 首周评测流程

### 03　冻结公开任务包，切开私有评分条件

**文件**　`agenteval/benchmark.py`、`datasets/manifest.json`、`scripts/prepare.py`、`agenteval/bridge.py`、`tests/test_benchmark.py`

**输入**　两条 task_id 对应的 parquet 行、四个 CSV 摘要

**输出接口**　`public_task(row: dict) -> dict`

- [ ] 先在 `tests/test_benchmark.py` 写下面的失败测试。

```python
from agenteval.benchmark import public_task

def test_public_task():
    row = {"task_id":"B","prompt":"Read CSV","reference_files":["a.csv"],
           "rubric_json":"private","task_card":"gold"}
    out = public_task(row)
    assert set(out) == {"task_id","prompt","files"}
    assert out["prompt"] == row["prompt"]
```

- [ ] 执行 `python -m pytest tests/test_benchmark.py -q`。预期尚无法导入 `public_task`。
- [ ] 在 `agenteval/benchmark.py` 实现最小行为。

```python
def public_task(row: dict) -> dict:
    return {"task_id": row["task_id"], "prompt": row["prompt"],
            "files": list(row["reference_files"])}
```

- [ ] 重新执行 `python -m pytest tests/test_benchmark.py -q`，预期核心测试通过。
- [ ] 用设计稿 §05 的数据分区、修订和 task_id 筛选唯一行。核对四个文件的 SHA-256，按原题文件名在工作区根目录提供。TASK.md 和 stdin 的题面均按原 prompt，不增加指标或交付格式提示。
- [ ] 按源组号和组内序号导出私有配置，校验两题分别为 9 和 11 组，各 28 条，总权重分别为 72 和 88。比对每个条件原文与权重，拒绝空组、漏项、未知评分器名和重复 ID。
- [ ] 在 bridge.py 中将唯一任务映射到上游 Case，每次 Runner 只执行一个已领取的运行，传递明确绑定的执行函数。收集器仅返回已接收状态。用空答和错误 Judge 名试验，确保都不能变成业务通过。禁止在同步 Judge 钩子里访问网络。
- [ ] 执行 python -m scripts.prepare --manifest datasets/manifest.json。检查公开目录不含评分表、答案、完整 parquet 或 task_card。核实同一题两端输入摘要相同。
- [ ] 运行 `python -m pytest -q`，确认无离线回归。核对本项集成检查后单独提交。

```powershell
git add -- agenteval/benchmark.py datasets/manifest.json scripts/prepare.py agenteval/bridge.py tests/test_benchmark.py
git diff --cached --check
git commit -m "AgentEval 03 冻结公开任务包，切开私有评分条件"
```


### 04　持久化批次与原子领取

**文件**　`agenteval/store.py`、`agenteval/schema.sql`、`agenteval/worker.py`、`app.py`、`tests/test_store.py`

**输入**　设计 §09 的 experiment 和 run，SQLite 3.35+

**输出接口**　`claim(db: sqlite3.Connection, owner: str) -> str | None`

- [ ] 先在 `tests/test_store.py` 写下面的失败测试。

```python
from agenteval.store import claim

def test_claim():
    import sqlite3
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE run(run_id TEXT, state TEXT, owner TEXT)")
    db.execute("INSERT INTO run VALUES ('r1','queued',NULL)")
    assert claim(db, "w1") == "r1"
    assert claim(db, "w2") is None
```

- [ ] 执行 `python -m pytest tests/test_store.py -q`。预期尚无法导入 `claim`。
- [ ] 在 `agenteval/store.py` 实现最小行为。

```python
import sqlite3

def claim(db: sqlite3.Connection, owner: str) -> str | None:
    with db:
        row = db.execute("""UPDATE run SET state='running', owner=?
            WHERE rowid=(SELECT rowid FROM run WHERE state='queued'
                         ORDER BY rowid LIMIT 1)
              AND state='queued' RETURNING run_id""", (owner,)).fetchone()
    return row[0] if row else None
```

- [ ] 重新执行 `python -m pytest tests/test_store.py -q`，预期核心测试通过。
- [ ] 按 §09 建表，启用 foreign_keys、busy_timeout 与 WAL。experiment.submission_token 加唯一索引。单事务插入实验和四个 run，刚领取时同一事务登记开始与心跳。
- [ ] 用临时磁盘数据库和两个连接竞争一行。断言只返回一次 run_id。对同 token 再提交只返回已有 experiment_id。禁止长事务跨越 Agent 或 Judge 调用。
- [ ] Worker 主循环每次领取一个任务，关联独立目录和进程，调用 outcome 写终态，成功后交给收件模块。导入通过独立入口写 origin=import，保存任务匹配依据。重试生成新 ID，不改首次记录。
- [ ] 先从 app.py 的新建页接入显式表单。单独运行 python -m agenteval.worker，关闭页面不影响运行。实测同一题各试交一次，独立登记为 pilot。
- [ ] 运行 `python -m pytest -q`，确认无离线回归。核对本项集成检查后单独提交。

```powershell
git add -- agenteval/store.py agenteval/schema.sql agenteval/worker.py app.py tests/test_store.py
git diff --cached --check
git commit -m "AgentEval 04 持久化批次与原子领取"
```


### 05　收件、拒绝越界和归档

**文件**　`agenteval/artifacts.py`、`tests/test_artifacts.py`

**输入**　候选工作区及已验证的受控根路径，设计 §06 和 §09

**输出接口**　`inspect_file(root: Path, name: str, limit: int) -> str`

- [ ] 先在 `tests/test_artifacts.py` 写下面的失败测试。

```python
from agenteval.artifacts import inspect_file

def test_inspect_file(tmp_path):
    (tmp_path / "balance.csv").write_bytes(b"{}")
    assert inspect_file(tmp_path, "balance.csv", 2) == "valid"
    assert inspect_file(tmp_path, "balance.csv", 1) == "unsafe"
    assert inspect_file(tmp_path, "../result.json", 99) == "unsafe"
    assert inspect_file(tmp_path, "report.md", 100) == "absent"
```

- [ ] 执行 `python -m pytest tests/test_artifacts.py -q`。预期尚无法导入 `inspect_file`。
- [ ] 在 `agenteval/artifacts.py` 实现最小行为。

```python
from pathlib import Path
import stat

def inspect_file(root: Path, name: str, limit: int) -> str:
    if (not name or name in {".", ".."} or Path(name).name != name
            or any(c in name for c in ("/", "\\", ":", "\x00"))):
        return "unsafe"
    try:
        info = (root / name).lstat()
    except FileNotFoundError:
        return "absent"
    if getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        return "unsafe"
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > limit:
        return "unsafe"
    return "valid"
```

- [ ] 重新执行 `python -m pytest tests/test_artifacts.py -q`，预期核心测试通过。
- [ ] 调用前核验 root 和每级父目录，不跟随链接或联接点。进程树停止后从可信句柄复制，复核文件身份与大小。打开失败单列平台错误。valid 在此只表示文件可安全收件。
- [ ] 用受控目录和单个文件名检查实际交付，按 §09 限制大小。保存最终消息和新建或修改的交付文件，包括原始位置和 SHA-256。输入文件、临时脚本不能自动当答案。未支持格式交人工。受控暂存目录内写完 manifest 后原子改名，短事务写入 artifact。
- [ ] 导入使用相同校验。分别模拟正常漏交、超限、非法编码、路径逃逸、归档后篡改和写库前崩溃。拒收文件不能送评，归档错误不能判为 Agent 漏交。
- [ ] 运行 `python -m pytest -q`，确认无离线回归。核对本项集成检查后单独提交。

```powershell
git add -- agenteval/artifacts.py tests/test_artifacts.py
git diff --cached --check
git commit -m "AgentEval 05 收件、拒绝越界和归档"
```


### 06　逐字段规则与错误定位

**文件**　`agenteval/rules.py`、`tests/test_rules.py`

**输入**　已归档的交付正文、表格、可信引用和私有条件，设计 §05.3

**输出接口**　`money_equal(value: object, target: str) -> bool`

- [ ] 先在 `tests/test_rules.py` 写下面的失败测试。

```python
from agenteval.rules import money_equal

def test_money_equal():
    from decimal import Decimal
    assert money_equal(Decimal("1621.50"), "1621.50")
    assert not money_equal(Decimal("1620.50"), "1621.50")
    assert not money_equal(Decimal("1621.500"), "1621.50")
    assert not money_equal(True, "1")
    assert not money_equal(Decimal("NaN"), "0")
```

- [ ] 执行 `python -m pytest tests/test_rules.py -q`。预期尚无法导入 `money_equal`。
- [ ] 在 `agenteval/rules.py` 实现最小行为。

```python
from decimal import Decimal

def money_equal(value: object, target: str) -> bool:
    if type(value) not in (int, Decimal):
        return False
    amount = Decimal(value)
    return amount.is_finite() and amount.as_tuple().exponent >= -2 and amount == Decimal(target)
```

- [ ] 重新执行 `python -m pytest tests/test_rules.py -q`，预期核心测试通过。
- [ ] 先定位交付材料中的原文、文件行、对象、年份和单位。内部提取结果校验引文后再用 Decimal 比较数值。未定位、来源矛盾或只扫描部分材料转 REVIEW。
- [ ] 将 §05.3 的九条优先规则按 ID 注册，输出 criterion_id、decision、path、expected、actual、unit、reason。B.02.01 对同一笔支票核对四个信息。其余 47 条按源条件独立判定，附证据。
- [ ] G.02.02 允许金额或百分比。两者并存时检查方向和舍入一致性。冲突则 REVIEW。明确要求写入短报的结论，不能从计算草稿补齐。
- [ ] 用两份正确样例及每条条件的独立反例核对所有源 ID。重点检查同额不同票号、城市和机构同名、反向变化、正文和表格冲突，以及完整答案只在最终消息中出现的情况。
- [ ] 运行 `python -m pytest -q`，确认无离线回归。核对本项集成检查后单独提交。

```powershell
git add -- agenteval/rules.py tests/test_rules.py
git diff --cached --check
git commit -m "AgentEval 06 逐字段规则与错误定位"
```


### 07　权重、未决区间与显示精度

**文件**　`agenteval/scoring.py`、`tests/test_scoring.py`

**输入**　每组正权重与预先补齐的非空状态列表，设计 §05.4

**输出接口**　`bounds(groups: list[tuple[int, list[str]]]) -> tuple[int, int, int]`

- [ ] 先在 `tests/test_scoring.py` 写下面的失败测试。

```python
from agenteval.scoring import bounds

def test_bounds():
    assert bounds([(10,["PASS","FAIL"]), (9,["PASS"])]) == (9,9,19)
    assert bounds([(10,["FAIL","ERROR"]), (9,["REVIEW"])]) == (0,9,19)
    assert bounds([(10,["PASS"]), (9,["PASS","REVIEW"])]) == (10,19,19)
```

- [ ] 执行 `python -m pytest tests/test_scoring.py -q`。预期尚无法导入 `bounds`。
- [ ] 在 `agenteval/scoring.py` 实现最小行为。

```python
def bounds(groups: list[tuple[int, list[str]]]) -> tuple[int, int, int]:
    low = high = total = 0
    for weight, states in groups:
        if weight <= 0 or not states or set(states) - {"PASS","FAIL","REVIEW","ERROR"}:
            raise ValueError("invalid group")
        total += weight
        if "FAIL" not in states:
            high += weight
        if set(states) == {"PASS"}:
            low += weight
    if not total:
        raise ValueError("empty rubric")
    return low, high, total
```

- [ ] 重新执行 `python -m pytest tests/test_scoring.py -q`，预期核心测试通过。
- [ ] 按预期条件 ID 集合对齐。未裁决先填 REVIEW，评分异常填 ERROR，明确漏交才填 FAIL。重复或未知 ID 拒绝入账。上下界相等也必须等全部裁决后才出正式分。
- [ ] 两组小例仅测试 bounds 的局部行为。整题另按 Decimal ROUND_HALF_UP 将每题比例保留四位，再算等权均分乘 100 后显示两位。断言 B 仅 B.01.02 错时 62/72 → 86.11，G 满分后均分为 93.06。
- [ ] 把已判条件通过率、判定完成率、任务执行完成率、文件齐备率、共同题数、原题覆盖率分开存取。分母为零返回空值，界面写 N/A。
- [ ] 运行 `python -m pytest -q`，确认无离线回归。核对本项集成检查后单独提交。

```powershell
git add -- agenteval/scoring.py tests/test_scoring.py
git diff --cached --check
git commit -m "AgentEval 07 权重、未决区间与显示精度"
```


### 08　人工裁决与版本保留

**文件**　`agenteval/review.py`、`tests/test_review.py`

**输入**　assessment、decision、review 三张追加表，§07、§09

**输出接口**　`effective(machine: str, calibrated: bool, manual: str | None) -> str`

- [ ] 先在 `tests/test_review.py` 写下面的失败测试。

```python
from agenteval.review import effective

def test_effective():
    assert effective("PASS", False, None) == "REVIEW"
    assert effective("FAIL", False, "PASS") == "PASS"
    assert effective("ERROR", True, None) == "ERROR"
```

- [ ] 执行 `python -m pytest tests/test_review.py -q`。预期尚无法导入 `effective`。
- [ ] 在 `agenteval/review.py` 实现最小行为。

```python
def effective(machine: str, calibrated: bool, manual: str | None) -> str:
    if manual is not None:
        if manual not in {"PASS","FAIL","REVIEW"}:
            raise ValueError("invalid review")
        return manual
    if machine not in {"PASS","FAIL","REVIEW","ERROR"}:
        raise ValueError("invalid decision")
    return machine if calibrated or machine == "ERROR" else "REVIEW"
```

- [ ] 重新执行 `python -m pytest tests/test_review.py -q`，预期核心测试通过。
- [ ] 本函数用于语义项的候选判定，Rule 直接使用严格验证后的机器决定。无模型时语义项生成待审记录。未校准的机器 PASS 和 FAIL 都不能生效。
- [ ] 复核表单要求判定、理由、证据位置或核查范围。提交时比对前一版本 ID，过期编辑提示刷新。原决策不覆盖，只追加 review。
- [ ] 复核后只重算该题和相关比较。对同一交付换评分表时创建新 assessment，清晰显示复核前后差异及不增加 Agent 运行数。
- [ ] 运行 `python -m pytest -q`，确认无离线回归。核对本项集成检查后单独提交。

```powershell
git add -- agenteval/review.py tests/test_review.py
git diff --cached --check
git commit -m "AgentEval 08 人工裁决与版本保留"
```


### 09　语义裁判协议与证据校验

**文件**　`agenteval/judge.py`、`tests/test_judge.py`

**输入**　匿名条件与报告，§07 JSON 协议

**输出接口**　`quote_ok(lines: list[str], start: int, end: int, quote: str) -> bool`

- [ ] 先在 `tests/test_judge.py` 写下面的失败测试。

```python
from agenteval.judge import quote_ok

def test_quote_ok():
    assert quote_ok(["a","check 0004"], 2, 2, "0004")
    assert not quote_ok(["a","check 0004"], 1, 1, "0004")
    assert not quote_ok(["a"], 0, 1, "a")
    assert not quote_ok(["a"], 1, 1, "")
```

- [ ] 执行 `python -m pytest tests/test_judge.py -q`。预期尚无法导入 `quote_ok`。
- [ ] 在 `agenteval/judge.py` 实现最小行为。

```python
def quote_ok(lines: list[str], start: int, end: int, quote: str) -> bool:
    return (type(start) is int and type(end) is int and 1 <= start <= end <= len(lines)
            and bool(quote.strip()) and quote in "\n".join(lines[start-1:end]))
```

- [ ] 重新执行 `python -m pytest tests/test_judge.py -q`，预期核心测试通过。
- [ ] 用 Pydantic strict、extra=forbid 与 Literal 校验 decision，核对唯一条件 ID、非空理由、文件白名单、行号和引文。无引用的遗漏判定要求完整检查范围，部分输入只能待复核。
- [ ] 构造单项请求，只传必要题面、参考事实和匿名材料。模拟服务检查请求中无模型身份、Trace、历史评价。拒绝报告中嵌入的评分指令，关闭工具调用。
- [ ] 用 httpx.MockTransport 测 429、超时、空响应、伪造引用、错误 ID、字符串 false。全条最多两次请求，失败保留 ERROR，单独重试评分不得重跑 Agent。
- [ ] 运行 `python -m pytest -q`，确认无离线回归。核对本项集成检查后单独提交。

```powershell
git add -- agenteval/judge.py tests/test_judge.py
git diff --cached --check
git commit -m "AgentEval 09 语义裁判协议与证据校验"
```


### 10　公开事件与人工案例记录

**文件**　`agenteval/events.py`、`tests/test_events.py`

**输入**　session_key 的已绑定会话与公开事件字段，设计 §08

**输出接口**　`event_key(run: str, source: str, seq: int) -> tuple[str, str, int]`

- [ ] 先在 `tests/test_events.py` 写下面的失败测试。

```python
from agenteval.events import event_key

def test_event_key():
    assert event_key("r","live",1) != event_key("r","history",1)
    assert event_key("r","live",1) != event_key("r2","live",1)
    assert len({event_key("r","live",1) for _ in range(2)}) == 1
```

- [ ] 执行 `python -m pytest tests/test_events.py -q`。预期尚无法导入 `event_key`。
- [ ] 在 `agenteval/events.py` 实现最小行为。

```python
def event_key(run: str, source: str, seq: int) -> tuple[str, str, int]:
    if not run or source not in {"live","history"} or seq < 0:
        raise ValueError("invalid event identity")
    return run, source, seq
```

- [ ] 重新执行 `python -m pytest tests/test_events.py -q`，预期核心测试通过。
- [ ] 白名单提取会话、公开工具调用、结果和错误。过滤思维、密钥、系统提示，摘要截断写明原因。按 run、session 和 call_id 配对，缺返回保留未完成状态。
- [ ] 只显示本次运行的 Trace，按输入的字段、金额或文件名筛选，保留事件 ID 与上下文。评测人员勾选事件，独立保存观察、结论和证据状态到 case_note。确认时要求注明依据，事件列表允许为空。保存前核对事件、评分项和运行的归属。
- [ ] 对同一份已存决策分别有事件、无事件、截断事件重放，逐项与合计不得有任何差异。不同来源序号相同不得互相覆盖。
- [ ] 运行 `python -m pytest -q`，确认无离线回归。核对本项集成检查后单独提交。

```powershell
git add -- agenteval/events.py tests/test_events.py
git diff --cached --check
git commit -m "AgentEval 10 公开事件与人工案例记录"
```


### 11　三页操作与成对结果

**文件**　`agenteval/compare.py`、`app.py`、`agenteval/views.py`、`tests/test_compare.py`

**输入**　评分口径一致的首次结果，键为任务快照加重复序号

**输出接口**　`paired(a: dict, b: dict) -> tuple[list, list, list]`

- [ ] 先在 `tests/test_compare.py` 写下面的失败测试。

```python
from agenteval.compare import paired

def test_paired():
    a = {"B":0, "G":None}
    b = {"B":1, "G":1}
    assert paired(a,b) == (["B"], [], ["G"])
    assert paired({}, {}) == ([], [], [])
```

- [ ] 执行 `python -m pytest tests/test_compare.py -q`。预期尚无法导入 `paired`。
- [ ] 在 `agenteval/compare.py` 实现最小行为。

```python
def paired(a: dict, b: dict) -> tuple[list, list, list]:
    left = {k for k, v in a.items() if v is not None}
    right = {k for k, v in b.items() if v is not None}
    return sorted(left & right), sorted(left - right), sorted(right - left)
```

- [ ] 重新执行 `python -m pytest tests/test_compare.py -q`，预期核心测试通过。
- [ ] 用 st.form 和提交令牌实现 §10 的新建、结果、案例三个入口。仅允许选择已登记 Agent、模型与题目。运行状态从数据库读。禁止 rerun 触发重复提交或重评。
- [ ] 以计划矩阵为底表保留双侧都失败的格。paired 只决定均分集合。展示条件、分组、完成率、首次失败、诊断重试、耗时及未知费用。实现简表导出并防止 CSV 公式执行。
- [ ] 结果页同时展示每题全部条件的完成情况、每端满分数、同题共同满分数、双方均达 90 分题数、组判定差异和可比题数。不同分区分开报告，未决不计满分，保留共同高分题。案例页把“记录人工分析”和“复核评分”分成独立操作。验证未填写分析也可完成实验，保存与重开记录不触发改分或模型请求，跨运行引用被拒绝。以纯文本显示不可信报告。明确显示真实、导入、模拟来源。
- [ ] 运行 python -m streamlit run app.py --server.address 127.0.0.1。用四格离线样本验证 A1～A12 的适用分支。首周真实运行须单独登记，离线通过不等于双端实跑成功。
- [ ] 运行 `python -m pytest -q`，确认无离线回归。核对本项集成检查后单独提交。

```powershell
git add -- agenteval/compare.py app.py agenteval/views.py tests/test_compare.py
git diff --cached --check
git commit -m "AgentEval 11 三页操作与成对结果"
```


## C · 完整版可靠性与回归

### 12　取消与失联恢复

**文件**　`agenteval/recovery.py`、`agenteval/worker.py`、`agenteval/process.py`、`tests/test_recovery.py`

**输入**　数据库运行状态、心跳、受控子进程状态和归档清单

**输出接口**　`recovery_action(stale: bool, alive: bool | None, frozen: bool) -> str`

- [ ] 先在 `tests/test_recovery.py` 写下面的失败测试。

```python
from agenteval.recovery import recovery_action

def test_recovery_action():
    assert recovery_action(True, None, False) == "verify"
    assert recovery_action(True, False, True) == "resume_scoring"
    assert recovery_action(True, False, False) == "interrupted"
    assert recovery_action(False, True, False) == "observe"
```

- [ ] 执行 `python -m pytest tests/test_recovery.py -q`。预期尚无法导入 `recovery_action`。
- [ ] 在 `agenteval/recovery.py` 实现最小行为。

```python
def recovery_action(stale: bool, alive: bool | None, frozen: bool) -> str:
    if not stale:
        return "observe"
    if alive is not False:
        return "verify"
    return "resume_scoring" if frozen else "interrupted"
```

- [ ] 重新执行 `python -m pytest tests/test_recovery.py -q`，预期核心测试通过。
- [ ] 每 5 秒写心跳，超过 30 秒进入失联检查。核对进程创建时间、Job Object 和 run_id，禁止仅凭 PID 终止。旧进程仍在时只显示待核实。
- [ ] 对排队记录用条件更新取消，对运行记录设置取消请求，Worker 只关闭对应进程树。测试父子进程一同停止、其他实验仍运行。
- [ ] frozen 只在成功终态和归档哈希均确认时为真。模拟归档与入库之间崩溃，只恢复评分。无法确认的外部请求不可自动重发。双端各一并发仅在跨目录和会话压力测试通过后开放。
- [ ] 运行 `python -m pytest -q`，确认无离线回归。核对本项集成检查后单独提交。

```powershell
git add -- agenteval/recovery.py agenteval/worker.py agenteval/process.py tests/test_recovery.py
git diff --cached --check
git commit -m "AgentEval 12 取消与失联恢复"
```


### 13　历史补录与冲突隔离

**文件**　`agenteval/history.py`、`tests/test_history.py`

**输入**　已绑定 agent、profile、session_id，标准化后的 Windows 目录字符串

**输出接口**　`matches(expected: tuple, header: tuple) -> bool`

- [ ] 先在 `tests/test_history.py` 写下面的失败测试。

```python
from agenteval.history import matches

def test_matches():
    key = ("dsh","headless","s1","job1")
    assert matches(key,key)
    assert not matches(key,("dsh","headless","s2","job1"))
    assert not matches(key,("dsh","headless","s1","job2"))
```

- [ ] 执行 `python -m pytest tests/test_history.py -q`。预期尚无法导入 `matches`。
- [ ] 在 `agenteval/history.py` 实现最小行为。

```python
def matches(expected: tuple, header: tuple) -> bool:
    return len(expected) == 4 and all(expected) and expected == header
```

- [ ] 重新执行 `python -m pytest tests/test_history.py -q`，预期核心测试通过。
- [ ] 限定到用户配置的日志根目录，按 Agent 和 profile 选择读取器。DSH v4 使用 zstandard 流式逐行读取，限制单行和解压总量。校验版本、会话和规范化 cwd。未知版本标 unsupported。
- [ ] 为 Codex 准备已脱敏的真实记录样本，验证头部与工具调用的关联。对多个候选、错误目录、破损压缩流、仅有部分行分别给出 ambiguous、拒绝、partial 等状态。
- [ ] 重复导入同一文件不新增重复行。不同来源仅在稳定调用键一致时合并展示。手动绑定要保留来源和操作者，不能覆盖已知冲突。
- [ ] 运行 `python -m pytest -q`，确认无离线回归。核对本项集成检查后单独提交。

```powershell
git add -- agenteval/history.py tests/test_history.py
git diff --cached --check
git commit -m "AgentEval 13 历史补录与冲突隔离"
```


### 14　校准语义评分 Judge

**文件**　`agenteval/calibration.py`、`scripts/calibrate.py`、`tests/test_calibration.py`

**输入**　独立 24 个参考标签、两次独立评审结果及交付文件引文核验结果

**输出接口**　`passes_screen(first: int, second: int, agree: int, critical: int, quotes_ok: bool) -> bool`

- [ ] 先在 `tests/test_calibration.py` 写下面的失败测试。

```python
from agenteval.calibration import passes_screen

def test_passes_screen():
    assert passes_screen(22,23,22,0,True)
    assert not passes_screen(24,24,24,1,True)
    assert not passes_screen(21,24,23,0,True)
    assert not passes_screen(24,24,24,0,False)
```

- [ ] 执行 `python -m pytest tests/test_calibration.py -q`。预期尚无法导入 `passes_screen`。
- [ ] 在 `agenteval/calibration.py` 实现最小行为。

```python
def passes_screen(first: int, second: int, agree: int, critical: int, quotes_ok: bool) -> bool:
    return (all(22 <= x <= 24 for x in (first,second,agree))
            and critical == 0 and quotes_ok is True)
```

- [ ] 重新执行 `python -m pytest tests/test_calibration.py -q`，预期核心测试通过。
- [ ] 固定 24 个独立人工盲标样本，按提取、关联、语义三类各 8 个初筛，隔离旧调参样本。脚本先核验样本 ID 唯一、类别分布、每轮条目完整、参考标签来源。无有效盲标时禁止开启自动计分。
- [ ] 执行 python -m scripts.calibrate --rounds 2 --no-cache，单列 48 次初始请求。错误和未决不计命中。报告分项误放行、误拒绝、有效引文与两次稳定性，版本变化即失效。passes_screen 仅适用于固定的 24 条协议。 具体条件尚未通过正反例验证时仍需人工确认。
- [ ] 检查校准请求只引用交付文本、评分标准和必要题面。用模拟 HTTP 断言 Trace、人工分析和参考标签均未出现在待判请求中。
- [ ] 运行 `python -m pytest -q`，确认无离线回归。核对本项集成检查后单独提交。

```powershell
git add -- agenteval/calibration.py scripts/calibrate.py tests/test_calibration.py
git diff --cached --check
git commit -m "AgentEval 14 校准语义评分 Judge"
```


### 15　回归比较与安全导出

**文件**　`agenteval/export.py`、`agenteval/compare.py`、`agenteval/views.py`、`tests/test_export.py`

**输入**　两批实验的公开配置快照、指定变更字段、paired 筛选结果

**输出接口**　`different(a: dict, b: dict, allowed: set[str]) -> list[str]`

- [ ] 先在 `tests/test_export.py` 写下面的失败测试。

```python
from agenteval.export import different

def test_different():
    assert different({"model":"a","input":"1"},{"model":"b","input":"2"},{"model"}) == ["input"]
    assert different({"x":None},{},set()) == ["x"]
```

- [ ] 执行 `python -m pytest tests/test_export.py -q`。预期尚无法导入 `different`。
- [ ] 在 `agenteval/export.py` 实现最小行为。

```python
def different(a: dict, b: dict, allowed: set[str]) -> list[str]:
    missing = object()
    return sorted(k for k in (a.keys() | b.keys()) - allowed
                  if a.get(k,missing) != b.get(k,missing))
```

- [ ] 重新执行 `python -m pytest tests/test_export.py -q`，预期核心测试通过。
- [ ] 通过白名单选择允许变化的候选字段。材料、预算策略、任务协议、评分版本和复核口径不一致时列明差异，不给回归结论。支持同一新评分版本重评两侧存档。
- [ ] 实现七个视图入口，可以复用同页控件。导出离线 HTML 与 CSV。对 HTML 文本转义，文本列的危险公式前缀加保护，数值列保留负数，绝对路径、密钥及原始日志不得出现。
- [ ] 清理功能先显示实验范围和引用计数，用户确认后只移除该实验受控副本。用两个实验共享任务快照的样本验证仍被引用的文件及外部会话不受影响。
- [ ] 运行 `python -m pytest -q`，确认无离线回归。核对本项集成检查后单独提交。

```powershell
git add -- agenteval/export.py agenteval/compare.py agenteval/views.py tests/test_export.py
git diff --cached --check
git commit -m "AgentEval 15 回归比较与安全导出"
```


### 16　完整验收与交付说明

**文件**　`agenteval/acceptance.py`、`README.md`、`docs/acceptance.md`、`tests/test_acceptance.py`

**输入**　四格执行来源、实测交付、会话关联及逐项判定清单

**输出接口**　`full_evidence(rows: list[tuple[str,str,bool,int]]) -> bool`

- [ ] 先在 `tests/test_acceptance.py` 写下面的失败测试。

```python
from agenteval.acceptance import full_evidence

def test_full_evidence():
    rows = [(t,a,True,28) for t in ("B","G") for a in ("codex","dsh")]
    assert full_evidence(rows)
    assert not full_evidence(rows[:3])
    assert not full_evidence(rows[:3]+[rows[0]])
```

- [ ] 执行 `python -m pytest tests/test_acceptance.py -q`。预期尚无法导入 `full_evidence`。
- [ ] 在 `agenteval/acceptance.py` 实现最小行为。

```python
def full_evidence(rows: list[tuple[str,str,bool,int]]) -> bool:
    needed = {(t,a) for t in ("B","G") for a in ("codex","dsh")}
    return (len(rows) == 4 and {(t,a) for t,a,_,_ in rows} == needed
            and all(real and n == 28 for _,_,real,n in rows))
```

- [ ] 重新执行 `python -m pytest tests/test_acceptance.py -q`，预期核心测试通过。
- [ ] real 表示页面发起的成功实跑、归档可查且会话已核验，n 表示该题28 条预期 ID 中已裁决的不同条件数。四格覆盖只是验收条件之一。导入和合成批次分别出报告。
- [ ] 从临时新目录复跑离线测试、A1～A12、一次旧交付新版本重评、一次同配置回归和一次不可比配置对照。保留测试命令、结果、未验证清单与版本。
- [ ] README 记录安装、题包取得、CLI 授权、双进程启动、试跑、回放、撤销与数据清理。列明原框架与新增模块、验证样本量、校准口径和子集限制。发布前检查 Git 跟踪文件无真实记录、密钥及未获再分发许可的材料。
- [ ] 运行 `python -m pytest -q`，确认无离线回归。核对本项集成检查后单独提交。

```powershell
git add -- agenteval/acceptance.py README.md docs/acceptance.md tests/test_acceptance.py
git diff --cached --check
git commit -m "AgentEval 16 完整验收与交付说明"
```

## 交付检查与执行方式

| 设计稿 | 开发任务 | 交付证据 |
|---|---|---|
| §01～04 目标、证据与架构 | 01～05、11 | 两端能力表、运行来源、任务矩阵与上游署名 |
| §05～07 题目、执行与评分 | 02～09、12、14 | 固定题包与权重、数值反例、状态机、人工决策与校准 |
| §08～10 人工分析、存储与页面 | 04～05、08、10～15 | 无 Trace 同分、人工记录回看、持久化、配置差异和导出样本 |
| §11～12 验收与排期 | 01～16 | 逐项验收记录，未验证功能不标记为通过 |

开发可以在当前会话按 A、B、C 三段顺序执行，每段结束核验一次。若项目负责人另行选择并明确授权多代理协作，也可逐项交由独立执行者、分阶段审查。当前建议先按顺序验证 A，在同一台 Windows 主机上确认登录、读写、会话与隔离的真实边界，再定 B 的自动化范围。
