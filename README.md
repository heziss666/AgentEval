# AgentEval · Agent 交付评测与评委分析

**同一份采购预算，为什么有的 AI 评委给分，有的扣分？按评语去改，又能不能改对？**

AgentEval 让 Codex 和 DeepSeek Harness（DSH）分别完成银行对账、采购预算等 17 道 [JobBench](https://github.com/Job-Bench/job-bench-eval) 职业任务。平台通过 CLI 执行任务，按原子评分条件（Atomic Rubric）对比两份交付。点开一项得分，就能核对评委的理由、文件原文和表格公式。

[本地体验](#本地运行) · [实验结果与案例](docs/analysis.md) · [复算公开数据](docs/results/README.md) · [代码导览](agenteval/README.md)

![AgentEval 首页。左侧按评委比较 Codex 和 DSH 的任务均分，右侧展示三位评委对实验副本的判定符合率](docs/results/overview.png)

在 DeepSeek、Kimi 和 Qwen 共同评完的 8 道 Main 中，三家在同样的 **7 道题**上给了 DSH 更高分。按覆盖全部 17 题的 Qwen 评分，Codex 均分为 **41.45**，DSH 为 **62.66**。

## 从一笔预备费看评分分歧

要求是先打九五折，再按折后设备价预留 10%。两份交付都算对了折扣，分歧出在**用哪个金额算这 10%**。

![采购预算的两条原子评分条件。第一项折扣计算全票通过，第二项预备费计算出现分歧](docs/results/budget.png)

**看原件**　Codex 把税费、运费和场地费也算进了基数。DeepSeek 和 Kimi 因此扣分，Qwen 读到了这些费用，却认为公式里包含折后价就够了。

**做对照**　我们用这张表的提取文本做了两个副本。一个只按折后价算，另一个把销售税也算进去，多计了 **21,907.475 美元**。

三位评委各判两轮，**六次都拒绝了反例，其中三次却指错了地方**。公式在 `C17`，DeepSeek 一次指向标题 `B17`，Qwen 一次引用另一方案的 `E17`，另一次引用了表中不存在的公式。

## 评委的判断有多可靠？

预算案例说明，AI 评委即使扣对了分，也可能说错原因。因此，我们进一步测试评委能否稳定区分正反例，并核查每次判定的依据。

- **实验副本**　从 17 道题中选出 30 条评分条件，基于真实交付构造 61 份正反例。三位评委各自独立评审两轮，共得到 **366 条判词**。
- **原始交付**　针对两个被评 Agent（Codex 和 DSH）实际提交的最终回答和文件，我们抽查了 99 个评分项，汇总了三位评委的 **447 条有效判词**。

我们逐条核查了这 **813 条判词**，既看结论是否符合参考，也看交付中的证据能否支持评委给出的理由。

![五维可靠性测试。三位评委分别评审 61 份完整副本两轮，按五类改动统计符合预设的次数](docs/results/reliability.png)

- **两轮一致，也可能两轮都错。** Qwen 两轮判定一致的 57 份副本中，19 份两轮都偏离预设。
- **只看结论会漏掉近一半依据问题。** 182 条依据有问题的判词中，87 条结论仍符合参考（47.8%）。
- **评委没有分歧，标准也可能有问题。** 11 条有设计风险的条件中，6 条的判定都符合参考。例如工程题只说报价依据越充分，预留比例越低，评分却要求恰好为 8%。

副本标签由设计者预设。26 条判词经人工复审，其余由助手核查。结论限于本次抽样。[查看复核报告 →](docs/audit17-reviewed.md)

## 本地运行

用 Python 3.11+ 在仓库根目录复算公开统计，无需 API 密钥。

```bash
python -m scripts.check_snapshot
```

<details>
<summary>在 Windows 上启动网页，体验银行对账和拨款分析两道示例</summary>

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[test]"
.venv\Scripts\python.exe -m scripts.prepare
.venv\Scripts\python.exe -X utf8 launch.py --open --seed
```

首次准备会下载题库。空库启动后，在[评测管理](http://127.0.0.1:8516/?page=manage)中选择“完整示例”，无需调用模型。

</details>

截图来自本地实验归档。公开版使用合成示例，未发布真实交付、模型回包和人工答卷。

[安装指南](docs/usage.md) · [网页操作](docs/study.md) · [数据与第三方来源](NOTICE.md)
