# Judge 提示词与上下文对照

这是一项本地诊断试验。原版记作 A，新版记作 B。B 保留 A 的输出协议，在系统提示词中增加四步核查，分别针对条件逻辑、证据是否适用、数据是否一一对应、判定与引文是否一致。修改仅在试验使用的 HTTP 客户端中生效，正式评测不受影响。

## 样本与指标

| 分组 | 目的 | 材料与运行方式 |
|---|---|---|
| dev | 定位已知错误，检查原本正确的判定是否退步 | 沿用原 20 个样本和上次的 A 版结果，同一配置执行 B |
| holdout | 检查新条件上的表现 | 选区邮寄、消防调度两道任务中的 5 个条件，10 份合成交付。每个样本分别跑 A 与 B，先后顺序平衡 |
| context | 检查是否引入单项之外的要求 | 观察主试验后选择 Qwen 的 4 个新样本，保留 A 版和交付，分别开关原题与组说明 |
| repeat | 核对单例改判是否能复现 | 单独复测 Kimi 的 H12，先 B 后 A |

每对样本有一个应通过和一个应失败的变体。只有两项都符合预期，整对才计为正确。单独记录误放、误拒、未决、修复、退步和持续偏差。预设核查行覆盖率只表示返回引用中是否包含指定行。有人可能用另一组证据得出正确结论，也有人引用正确却给出错误判定。

所有标签都来自样本设计者。原样本参与了 B 的设计，不能用于独立验收。新样本与原样本按任务划分，但每个维度只有一对。context 与 repeat 是事后追加的探索，不计入主样本数。不要把提示词变体的两次调用当成两道独立题目。

## 复核方法

本机已有冻结输入与结果时，运行以下命令可离线生成 HTML 和 JSON。输出默认保存在 `data/judge-ab-v1/`。报告脚本使用本机模拟客户端复原请求并核对摘要，不需要 API Key。

```powershell
python -X utf8 -m scripts.report_judge_ab
python -X utf8 -m pytest -q tests/test_judge_ab.py
```

首次准备数据时需要原始题库和 `data/judge-hard-v1/` 的样本与两份历史成绩。两种模型的原始配置必须保持一致。下列命令按需运行，线上请求按量计费。每个步骤完成后再运行同一模型的下一步，已记录的非异常判定会保留。密钥沿用项目根目录的本地配置。

```powershell
python -X utf8 -m scripts.judge_holdout
python -X utf8 -m scripts.judge_ab kimi dev
python -X utf8 -m scripts.judge_ab qwen dev
python -X utf8 -m scripts.judge_ab kimi holdout
python -X utf8 -m scripts.judge_ab qwen holdout
python -X utf8 -m scripts.judge_ab qwen context
python -X utf8 -m scripts.judge_ab kimi repeat
```

原题、评分条件、交付片段和 Judge 返回的引文会出现在本地报告中。公开分享前应检查数据授权，报告和原始记录默认不进入 Git。
