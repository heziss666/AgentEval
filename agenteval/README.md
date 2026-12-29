# 代码导航

[项目介绍](../README.md) · [使用说明](../docs/usage.md) · [研究报告](../docs/audit17-reviewed.md)

## 沿着一份交付读代码

1. [benchmark.py](benchmark.py) 校验题库与输入材料。Agent 可见内容与评分用的条件分开生成。
2. [store.py](store.py)、[schema.sql](schema.sql) 保存执行队列、尝试和评分版本。[worker.py](worker.py) 调度任务，[bridge.py](bridge.py) 接入上游执行器，[runtime.py](runtime.py) 负责 CLI 适配。
3. [artifacts.py](artifacts.py)、[xlsx.py](xlsx.py) 与 [supplement.py](supplement.py) 处理文件、表格与补收。[history.py](history.py) 读取对应会话记录，供事后查看。
4. [judge.py](judge.py) 和 [line_api.py](line_api.py) 处理判定与引文。[scoring.py](scoring.py) 计算组分，[reports.py](reports.py) 生成报告。
5. [views.py](views.py) 是 Streamlit 主入口。[study.py](study.py) 组织单题内容，[study_cases.py](study_cases.py) 关联诊断样本。[web](web/) 存放网页脚本和样式，[content](content/) 存放中文题意、术语与阅读说明。

## 沿着一次评委判定读代码

| 关注点 | 模块 |
| --- | --- |
| 评委配置与调用 | [credentials](credentials.py) · [DeepSeek](deepseek_judge.py) · [Kimi](kimi_judge.py) · [Qwen](qwen_judge.py) |
| 交付副本与双轮诊断 | [full_pairs](full_pairs.py) · [diagnostics](diagnostics.py) · [triple](triple.py) |
| 人工补审与评分条件复审 | [clarify](clarify.py) · [design_review](design_review.py) · [design_results](design_results.py) |
| 统计与核查 | [audit_metrics](audit_metrics.py) · [audit_review](audit_review.py) · [公开数据核验](../scripts/check_snapshot.py) |
| 评委分析页面 | [核心发现](web/insights.js) · [五维测试](web/reliability.js) · [判词与条件](web/audit.js) |

运行所需的数据、缓存和凭据与代码分开存放。首次安装见[本地运行](../README.md#本地运行)。
