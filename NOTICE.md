# 项目来源

- [fragres/agent-eval-suite](https://github.com/fragres/agent-eval-suite/tree/c08870c8cc984cfab9a4769798c1f334c43e7d37) 固定于 c08870c8cc984cfab9a4769798c1f334c43e7d37。源代码和测试位于 third_party/agent-eval-suite，附带原 [MIT 声明](third_party/agent-eval-suite/LICENSE)。平台使用 Case、Expectation 和异步 Runner 封装一次真实 CLI 任务。自定义 Receipt 仅核实运行结果的结构。
- [JobBench](https://github.com/Job-Bench/job-bench-eval) 提供任务定义与分组计分方法。[数据固定修订](https://huggingface.co/datasets/JobBench/job-bench/tree/63da70a21cd45caaa3fb0769701fe0c1bbff58de) 提供题面、材料、评分条件和权重。下载材料使用时遵循上游条款，源码包不包含 parquet 或 CSV 原文件。本地评分实现与官方 Judge 配置不同，结果不作官方榜单成绩。
- 本项目新增内容包括数据快照、CLI 适配、桌面运行管理、交付归档、条件评分、人工改判、Trace 查阅与人工案例记录、回归对比、离线演示和本地网页。

## 数据与研究材料

题面中文对照、条件释义和部分核查示例基于 [JobBench 数据集](https://huggingface.co/datasets/JobBench/job-bench) 整理，数据卡标注 MIT。题目中的人物、编号和业务情境均用于基准核查。公开版本提供题库版本及摘要、部分案例说明和按题汇总统计。运行时下载的素材、第三方参考 PDF、交付原件、数据库、模型响应归档与个人复审答卷不随仓库发布。

[agent-eval-suite 的 MIT 许可](third_party/agent-eval-suite/LICENSE)适用于所保留的上游组件。请分别查阅各来源的授权说明。
