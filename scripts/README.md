# 脚本导航

[项目首页](../README.md) · [实验与报告索引](../docs/README.md) · [17 题复审汇总](../docs/audit17-reviewed.md)

在仓库根目录用 `python -m scripts.模块名` 运行脚本。只看结果时，阅读上面的汇总即可。完整复算需要原始运行、评委响应和复审答卷，公开题库本身无法还原这些记录。

## 先选执行范围

| 用途 | 入口 | 数据与副作用 |
| --- | --- | --- |
| 核对公开统计 | [check_snapshot.py](check_snapshot.py) | 用 Python 标准库核对 17 题汇总，无需私有数据。显式使用 `--export` 才会读取本机归档、更新 CSV。 |
| 准备固定题库 | [prepare.py](prepare.py) | 缺少文件时从 Hugging Face 下载并校验摘要。可用 `--from-dir` 从已有目录读取。`--references` 还会尝试获取公开参考 PDF。 |
| 检查本机环境 | [doctor.py](doctor.py) | 需要已准备的题库，初始化本地存储并检查 CLI 及评委配置，不执行评测题。 |
| 验证网页与判词关联 | [check_study.py](check_study.py) | 依赖原项目的 17 题本机快照，逐项检查运行、引用、补评与合并核查记录，不请求模型。 |
| 了解指标计算 | [audit_metrics.py](../agenteval/audit_metrics.py) · [覆盖测试](../tests/test_analysis_overview.py) | 追溯 813 条有效判词、82 项原件首轮对照、同轮三方比较与副本双轮稳定性。 |

## 有完整归档时，如何复查

本地运行与评委响应保存在 `data/`，阅读索引和人工复审材料保存在 `.local/reading/`。这些目录不随源码发布。仅检查当前归档可运行以下两条命令，无需启动评测进程。

```powershell
python -X utf8 -m scripts.check_study
python -X utf8 -m scripts.report_early_double
```

[report_early_double.py](report_early_double.py) 将五维双轮汇总打印到终端。合并了早期九题与后续八题，费用只计算早期补判。

### 需要重建索引或报告时

以下步骤仅使用已有材料，不调用评委。会写入本地索引、导出文件或覆盖同名报告。只运行需要的步骤。

| 顺序 | 入口 | 读取与生成 |
| --- | --- | --- |
| 1 | [study_import.py](study_import.py) | 从旧的输出目录导入九份指定快照。已有同名文件内容不同时停止。还需保留数据库、原件、判词和人工答卷。 |
| 2 | [early_double.py](early_double.py) 的 `--index` 模式 | 重新核对早期完整副本的双轮记录，写入独立索引。不要附加 `--run`。 |
| 3 | [audit330.py](audit330.py) → [reconcile330.py](reconcile330.py) | 构建八题的 330 条核查记录，结合 26 条人工判词复审。已有匹配的索引可直接沿用。 |
| 4 | [audit_combined.py](audit_combined.py) | 加入早期九题核查、交付补审和缺判清单，生成合并索引及 [17 题初筛报告](../docs/audit17.md)。 |
| 5 | [agenteval.design_results](../agenteval/design_results.py) | 用完整的 22 条条件复审答卷生成核对记录，分别保留人工原票与助手补判。 |
| 6 | [report_audit17.py](report_audit17.py) | 重新生成 [复审报告](../docs/audit17-reviewed.md) 和本机的条件与判词对照 CSV。 |

网页通过 [study.py](../agenteval/study.py) 校验索引来源。脚本旁的 `early_findings_*.txt`、`audit_*.txt`、`reconciled_*.txt`、评审卡片和 [HTML 模板](templates/)参与核查或报告生成，移动或编辑前应检查引用及版本校验。

## 按研究环节找代码

| 环节 | 入口 |
| --- | --- |
| 附件预览与中文对照 | [study_sources.py](study_sources.py) 提取 PDF 与工作簿，需要 PyMuPDF 和 openpyxl。[study_translate.py](study_translate.py) 使用预先准备的本地翻译模型及 ctranslate2、sentencepiece。 |
| 原始交付复核 | [report_natural51.py](report_natural51.py) 汇总早期 51 项。[main_review48.py](main_review48.py) 和 [report_main48.py](report_main48.py) 对应后续 48 项。 |
| 实验副本与判定 | [full_review.py](full_review.py) 对应早期完整副本复审。[five_revised.py](five_revised.py) 记录 B09、B29 修订，[report_five_campaign.py](report_five_campaign.py) 汇总后续三批。 |
| 判断依据与评分条件 | [audit_taxonomy.py](audit_taxonomy.py) 定义初始分类，[audit_combined.py](audit_combined.py) 扩充合并口径，[audit_review.py](../agenteval/audit_review.py) 应用条件复审结果。 |
| 成绩与调用成本 | [report_three.py](report_three.py) 分别汇总三家结果，[main_complete.py](main_complete.py) 对齐后续八题交付，[main_costs.py](main_costs.py) 核对相应批次的用量。 |
| 历史验证 | [check_p1.py](check_p1.py) 检查题库材料，[check_diagnostics.py](check_diagnostics.py) 验收早期试点，[report_judge_ab.py](report_judge_ab.py) 对照旧提示词。历史结果不重复加入当前统计。 |

## 哪些入口可能产生费用

下列入口用于执行或补充实验，阅读网页、验证已有报告均无需运行。部分操作会把题目或交付内容提交给配置的模型服务。

- **真实执行**　[probe.py](probe.py) 调用 Agent CLI。[calibrate.py](calibrate.py)、[qwen_audit.py](qwen_audit.py)、[natural51.py](natural51.py) 涉及评委请求。
- **显式补判或评测**　[early_double.py](early_double.py)、[five_run.py](five_run.py)、[five_campaign.py](five_campaign.py)、[judge_deepseek.py](judge_deepseek.py)、[qwen_supplement.py](qwen_supplement.py) 和 [qwen_nine_supplement.py](qwen_nine_supplement.py) 带 `--run` 时可发送请求。后两项分别对应 13 项和 41 项交付补评。
- **接口探测与历史试验**　[check_qwen.py](check_qwen.py) 和 [start_kimi.py](start_kimi.py) 的 `--probe` 会发送合成题。[kimi_pilot.py](kimi_pilot.py)、[run_hard_judge.py](run_hard_judge.py)、[judge_ab.py](judge_ab.py) 和 [judge_full.py](judge_full.py) 也可能直接执行评测，不能只靠有无 `--run` 判断是否离线。
