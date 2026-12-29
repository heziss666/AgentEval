# 安装与使用

[项目介绍](../README.md) · [脚本导航](../scripts/README.md) · [研究页操作](study.md)

## 开始使用

在本机已配置好依赖的项目目录双击 **start.cmd**。网页默认地址为 [127.0.0.1:8516](http://127.0.0.1:8516)。已有服务运行时直接打开地址。终端方式如下。

```powershell
python -X utf8 launch.py --open --seed
```

新环境建议使用 Windows、Python 3.11～3.13，首次从仓库根目录执行下列命令。依赖安装在独立环境。任务下载一次后可以离线使用。已有同版数据可用 `--from-dir` 指向含 easy.parquet、tasks.parquet 和清单中 75 份原始输入的目录。

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[test]"
.venv\Scripts\python.exe -m scripts.prepare
.venv\Scripts\python.exe -X utf8 launch.py --open --seed
```

启动器只在空数据库里创建一次合成示例。使用 `--port 8517` 可换端口。按 Ctrl+C 关闭从终端启动的服务。已有实验保存在 data/local，重启可接着看。只看示例、查看题目和人工复核均不调用模型。独立启动时分别使用 `python -m agenteval.worker` 和 `python -m streamlit run app.py`，同一数据目录只开一个 Worker。

### 可选的补充资料

另有 4 份公开参考 PDF，涉及工程造价、GPU 集群审计和月末关账。缺少这些文件时可阅读题目和其他附件，执行需要这些文件的任务前仍须完成校验。需要预览输入内容时先补齐文件，再创建本地文本索引。下列操作会下载材料、安装依赖并写入本机缓存，不调用模型。译文缓存与真实实验归档需单独准备。

```powershell
.venv\Scripts\python.exe -m scripts.prepare --references
.venv\Scripts\python.exe -m pip install -e ".[preview]"
.venv\Scripts\python.exe -X utf8 -m scripts.study_sources
```

## 推荐的第一次体验

1. 在网页上打开“查看已有示例与实验”或访问 [评测管理](http://127.0.0.1:8516/?page=manage)，打开“实验概览”，查看“完整示例”。四个格子有醒目的合成标记。两个预设错误分别是账本余额少 1 美元、两年共有受助者少 10 个。示例分数由预设逐条判定和正式计分函数计算，不能解读为真实系统能力。
2. 在“结果对比”切换两题，勾选只看不同项。去“案例复核”选择 DSH 对账，选 B.01.02。核对交付、原文证据与分组扣分。
3. 进入“Trace 与人工分析”，选事件写观察。记录不改分。要修改判定，请在“交付与评分复核”填写复核人、理由和依据。原始判定与改判记录都会保留。
4. 在“重新评分”创建独立版本。切换历史版本可以核对变化。合成回放恢复原预设判定。真实和导入运行直接使用已冻结的交付。
5. 新建第二次实验后，在“回归与导出”选择基线和候选。页面展示可比题、差异和配置不一致原因。HTML 和 CSV 包括判定理由，分享前请检查内容。

在“运行中心”可以取消运行。诊断重试会新建一次尝试。若要撤销改判，选择原条件，再提交一条带理由的复核记录。选择“待复核”可以恢复未决状态。若要清除整个实验，在“回归与导出”展开“清除本地实验”，核对当前实验和运行数，输入实验 ID 前八位后确认。清除无法撤销，建议先导出。共用题库及外部 CLI 的会话文件会保留。

## 四种来源

| 来源 | 实际操作 |
|---|---|
| 本机执行 | 串行调度已选择的 Codex 或 DSH，创建独立工作区。账号和额度由本机 CLI 管理 |
| 单端运行 + 另一端导入 | 一端自动运行，另一端只等待人工提交，结果页逐格标明来源 |
| 手动导入 | 为各格粘贴最终消息或上传 .md、.txt、.csv、.tsv、.json、.markdown。每格只允许首次提交，新尝试另留记录 |
| 合成示例 | 模拟工具事件和判定，完全离线。只用于产品演示和回归测试 |

## CLI 与账户

先看“环境检查”。帮助可用只能确认命令存在。真实探针会消耗模型额度，用随机值验证文件读写和会话关联；探针报告不能证明任意路径都已隔离。运行正式任务前确认本机账户可用。只允许固定参数与已登记的模型，界面不接受 shell 命令。

- Codex 需要可用的 CLI 登录。被测 Codex 默认使用 GPT-6.1 Terra，推理强度为高（`high`）。新实验可另选本机默认模型或通过 AGENTEVAL_CODEX_MODELS 登记的模型。诊断重试沿用已指定的模型，原记录未指定模型时使用 Terra 高。旧记录保留，Judge 单独配置。可用 AGENTEVAL_CODEX 指定绝对 exe 路径。若 Windows 独立沙箱启动失败，在支持的机器上先执行下方检查。成功后可只为平台启用 MXC。[Windows 沙箱说明](https://learn.chatgpt.com/docs/windows/windows-sandbox)
- DSH 优先查找 dsh.exe，也支持桌面版内置 Node 入口。可配置 AGENTEVAL_DSH 或 AGENTEVAL_DSH_JS 与 AGENTEVAL_NODE 的绝对路径。headless 使用默认模型和独立凭据，需在启动平台的环境中配置 DEEPSEEK_API_KEY 或正常配置 DSH_HOME。不要将密钥提交到仓库。[官方说明](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/bundle/headless/README.md)
- 非敏感配置可放在本机 .local/settings.json。环境变量优先，改动后重启服务。隔离策略失败时不自动关闭沙箱或放宽权限。

```powershell
codex -c windows.sandbox=mxc sandbox --include-managed-config --permission-profile :workspace -- cmd.exe /d /c echo MXC_OK
$env:AGENTEVAL_CODEX_MXC = "1"
python -m scripts.doctor
```

## 评分与 Judge

原题不加字段提示。结果评分只用最终消息和交付文件，按源英文评分条件逐一判定。首批 9 条有保守的确定规则，能识别有限的英文表达。证据模糊、正文冲突或暂不支持的格式交给人工。其他条件可交给 Judge 逐条核验。没有 Judge 时可在案例页手动完成。缺少外部服务不会伪造语义分。

### 配置 Judge

在项目根目录的 `.env` 中分别填写 `DASHSCOPE_API_KEY`（Qwen 北京百炼）和 `MOONSHOT_API_KEY`（Kimi 国内），每行一个 `名称=值`。使用 UTF-8 编码。两种启动器和试验脚本会从同一位置读取，进程环境变量优先。文件以明文保存，已列入 Git 忽略规则，请勿随项目打包或分享。不要将密钥放进题目、交付目录或公开日志。

### 北京百炼千问 Judge

本机选定 `qwen-plus`，版本 `qwen-lines-2`。在 Windows 中先关闭旧的服务与 Worker，双击 `start-qwen.cmd`。如果环境和项目 `.env` 均未提供密钥，启动器会提示本次临时输入。普通启动器仍可用于离线查看评测。无密钥时本机千问配置保持未就绪，不回退到 CLI。

在其他环境中，可按以下方式设置非敏感配置。北京地域的密钥由本机环境变量 `DASHSCOPE_API_KEY` 提供。支持北京公共地址和北京业务空间专属地址。地域及调用规范见[阿里云百炼 OpenAI 兼容接口](https://help.aliyun.com/zh/model-studio/compatibility-of-openai-with-dashscope)和[结构化输出](https://help.aliyun.com/zh/model-studio/qwen-structured-output)。

```powershell
$env:AGENTEVAL_JUDGE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"
$env:AGENTEVAL_JUDGE_MODEL = "qwen-plus"
$env:AGENTEVAL_MAIN_FULL_TEXT = "1"
python -X utf8 -m scripts.check_qwen
```

普通检查只验证配置。设置好密钥后，`python -X utf8 -m scripts.check_qwen --probe` 会请求合成题并检查证据，最多两次计费请求。不要把密钥发给聊天助手。与历史版本比较时应对同一组冻结交付新建评分版本。旧版分数不覆盖，不跨 Judge 混算。模型别名可能随服务更新。

千问通过非流式 Chat Completions 返回 JSON，关闭思考模式，温度为 0。服务只收到英文题面、评分组、单项条件和带匿名编号及行号的交付材料。模型返回行号，本地恢复原文，校验不通过的回答不计分。每项最多两次，HTTP 超时参数为 120 秒。遇到 401、402、403、404 或 429 时暂停当前评分任务的后续请求。长文选项仅对 Main 提升至 220,000 字符。原始 24 条盲标上，千问两轮各命中 12 条，未通过筛查。建议用于复核参考，保留当前正式成绩。详见 [P1 对照记录](p1.md)。

### Kimi 国内 API Judge

关闭原有 AgentEval 服务和 Worker 后双击 `start-kimi.cmd`。本次启动会选择国内 Moonshot API，默认 `kimi-k3.1-pro`，推理强度 high。也可用 `python -X utf8 -m scripts.start_kimi --model kimi-k3.2-flash`。启动器依次检查环境变量和项目 `.env` 的 `MOONSHOT_API_KEY`，都未配置才会在终端提示临时输入。

- `python -X utf8 -m scripts.start_kimi --check` 离线检查配置，不连接模型。
- `python -X utf8 -m scripts.start_kimi --probe` 只发送一道合成题，最多两次付费请求。校验返回的 JSON 和行号。

本机如已准备好 `data/kimi-pilot/cases.json`，可在 Kimi 会话的环境检查页运行「Kimi 证据识别试验」。样本含两份交付的全文变体，不随仓库分发。启动前核对样本指纹，先测合成题，再打乱顺序对 16 个样本各评两轮。只发送题目、组上下文、单条条件和交付正文。试验按量计费，限流后可续跑，已完成判定保留。结果独立保存至 `data/kimi-pilot/results.json`。每组对照需要两端都符合预期才算通过，预期标签未经独立盲标。此试验无法衡量同一请求包含多条条件时的相互影响。
- 启动服务后在新实验中选择 Judge，或在案例复核中创建新的评分版本。发送原题、评分组、单项条件和匿名文件名对应的完整正文。文本本身可能包含身份信息。失败时保留未决或异常，不改用其他模型。Main 上限 220,000 字符，Easy 上限 64,000。未运行时不产生评分费用。
- GPT Judge 已停用。历史结果可查，被测 Codex 继续独立配置。切换裁判后使用完整评分版本，避免和旧判定混合。千问校准专页仍专用于千问。

接口参考 [Kimi 快速开始](https://platform.kimi.com/docs/get-api-key)、[模型参数](https://platform.kimi.com/docs/api/models-overview) 和 [JSON Mode](https://platform.kimi.com/docs/guide/use-json-mode-feature-of-kimi-api)。

### DeepSeek 官方 API Judge

用 `start-deepseek.cmd` 显式启动。以 `deepseek-v4-pro` 的 high 思考强度请求官方 `https://api.deepseek.com`，采用原有 JSON 判定、匿名文件编号和证据行校验。可在项目根目录的 .env 或当前进程设置 `DEEPSEEK_JUDGE_API_KEY`，也可以在启动器里仅为本次输入。项目程序不自动读取 DSH 凭据，不把 Judge 专用变量传入两端 Agent。旧的启动器和正式评分版本不变。

在「Judge 诊断」的「完整交付验证」和「能力评测」选择 DeepSeek，分别查看两批原版 A 结果。提示词 B、历史回归和上下文消融不包含 DeepSeek。打开诊断页不收费，另行试跑需要明确启动。[DeepSeek 批次说明](judge-full.md#deepseek-原版-a-对照)

### 其他兼容 HTTP Judge

如要启用可选的兼容 Chat Completions 服务，在启动前配置下列变量。接口必须支持 JSON 对象响应。不要把密钥放进浏览器或截图。用户选中发送时题面、当前评分条件、匿名文件名及交付全文会发往该服务。正文可能包含身份信息，原始 Trace 不发送。

| 环境变量 | 用途 |
|---|---|
| AGENTEVAL_JUDGE_URL | 服务基地址，含 /v1，程序另加 /chat/completions |
| AGENTEVAL_JUDGE_MODEL | 裁判模型 ID |
| AGENTEVAL_JUDGE_KEY | 令牌，本机回环服务可不填 |
| AGENTEVAL_HOME | 可选的实验数据库、工作目录和归档根路径 |
| AGENTEVAL_DATASETS | 可选的固定数据目录 |

HTTP 每项最多两次请求，每次等待上限约 60 秒。勾选发送后默认采用自动计分，也可关闭自动计分仅保留建议。六题基线两端共 332 条，含重试至多 664 次请求。新增 S 两端 56 条，T、F 两端共 146 条。默认仍选原两题，不勾选发送就不会调用 Judge。

### 成绩与复核

自动计分要求明确结论及可定位的非空原文证据。CLI 或千问声明整项遗漏且核查范围与全套交付相符时可判未通过。其他 HTTP 接口无引文的缺项保留待核。调用错误、未解析文件和不确定结论不算零分。已完成的建议版可以在“重新评分”中用现有建议生成新版本，无需再次调用模型。历史版本、人工记录与自动初判各自保留。人工改判立即重算，选择“待复核”可将已裁决项退回未决。

每组全通过才获得组权重。对账 9 组 28 条满权重 72，拨款 11 组 28 条满权重 88。一个条件未决时仍展示区间，全部裁决才出该题正式分。题内按权重计算并保留四位比例，可比题等权平均。正好相同的任务快照和判分配置才能配对。超时与执行故障单列，诊断重试不替换首次尝试。

**独立校准**　可先按 [盲标步骤](p0.md) 导出。手工准备时使用 data/calibration.jsonl，每行一个 JSON 对象，字段包括 id、category、criterion_id、text、label、critical。category 为 numeric、matching、semantic，各 8 个独立样本，每类同时有 PASS 与 FAIL。label 是人工参考答案，critical 为布尔值，至少一个关键负例。使用 `python -m scripts.calibrate --rounds 2 --no-cache` 会对该服务执行两轮独立调用，输出正确数、稳定性、误放行和误拒绝。每轮与一致性各至少 22/24，且无关键误放行，仅表示通过小样本筛查。程序不会因此自动开放全部语义判分。

## 实现范围

- 63 道 Easy 和 65 道 Main 可查题面，已接入 7 道 Easy 和 10 道 Main。请同时看配对覆盖数、满分与共同高分情况，不能以该子集代表整个基准。
- SQLite WAL、独立 Worker、受控进程树、取消及中断检测。崩溃后先检查记录再重试，防止重复计费。评分版本不覆盖旧记录。导入支持文本类文件，XLSX 读取使用专用提取流程，单元格公式不在平台执行。
- 同次运行的 CLI 公开事件可查，按精确会话 ID 与目录补录 Codex JSONL、DSH v4 Zstandard 日志。日志版本未知、冲突或截断会给出提示。外部会话路径可由 AGENTEVAL_CODEX_HISTORY 或 AGENTEVAL_DSH_HISTORY 指定。程序只读取目标会话，不删除外部日志。
- 平台只监听本机。独立目录不保证读隔离。只在可信本机处理公开题，严谨对比还需独立受限账户或隔离环境。切勿把数据目录暴露为网站或放入 Git。费用无法可靠取得时显示未知。
- [设计稿](superpowers/specs/2026-12-19-agenteval-design.md)和[计划](superpowers/plans/2026-12-19-agenteval.md)保留设计时内容。当前的研究范围见[项目介绍](../README.md)。[上游来源](../NOTICE.md)

### 补收实际交付的文本 PDF 或静态 HTML

当一次真实运行已成功，但平台因无法读取附件而把整份交付留待检查时，可先在工作目录中对照最终回复检查文件名、页数、正文和表格。确认是可信的本地文本 PDF 或静态 HTML 后，在项目根目录执行以下命令。第二条中的运行 ID 取自该次运行，`--auto` 会调用已配置的 Judge 并消耗额度。省略它只跑本地规则。

```powershell
python -m pip install -e ".[attachments]"
python -X utf8 -m agenteval.supplement "替换为运行ID" --auto
```

补收沿用原回答与文本附件，将提取出的分页文字、文件名及原件 SHA-256 固定在新评分版本。每次运行最多补收一次，旧版本仍可查看。原件来自补收时的工作目录，无法反向证明运行结束到补收之间文件未变化。仅对正文评分，不验证版式、图片或扫描件。不支持的文件、加密、空页或超限都会中止。若有已核对的临时渲染文件，可逐一附加 `--exclude-build build/preview.png`，只允许 build 目录内的 PNG、HTML 或 PDF。被排除项保留文件名和摘要，不提交给 Judge。

静态 HTML 按源文件提取文字和简单表格，不执行脚本、不加载外部资源、不解释 CSS。需要事先确认没有隐藏内容或依赖渲染才能读出的要素。

## 测试

准备好固定数据后在仓库根目录执行 `python -m pytest -q`。默认测试使用临时数据库、模拟 CLI 和 HTTP，外部探针需要单独发起。Windows 主机可验证 Job Object 终止子进程。测试不会读取真实历史会话内容。
