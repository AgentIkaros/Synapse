# 有限科研演示

在发行根（含 tools/ 和 engineering-kit/ 的目录）运行。先确认获准在同级创建以下全新输出目录。预测实验命令为 `python -I -B -X utf8 engineering-kit/0.4.5/kit/kit.py research ../Forecast-01`。只在不存在的目标目录内写本轮实验。固定周模式需求数据，预设两个参数提案，以同一开发集的绝对误差和筛选。第一轮选择一周间隔，第二轮试两周，变差就回到前一个选择。只对最后的选择做一次终评。已公开的样本和种子只能用于回放。

[运行器](demo.py)、[预算及故障检查](verify.py)、参考记录（旧版记录或专属基准未附）。固定 196 次预测，包括基线、两轮各 56 次及终评 28 次。预算不足、模拟中断或越界提案保留原选择，不进入终评。没有外部模型调用、抓取、训练或自动发布。

另有 [合成排队试验](adaptive.py)。在发行根执行 `python -I -B engineering-kit/0.4.5/kit/research/adaptive.py ../Queue-01 start` 固定开发及终评种子。两次 step 只输入 batch、wait 两个整数和 hypothesis 说明，最后 finish 保存选择。脚本内的模型名是试验设计字段，脚本本身不连接或调用模型。评分人独占数据与脚本。禁止将已揭盲集用作新盲测。

方法参考 [autoresearch](https://github.com/karpathy/autoresearch)。仅在授权且指标固定的课题上按预算迭代，绝不由提案者改评分、授权或基线。

[V9 研究流程](../architecture/PROTOCOL.md) 适用于多种方法；科研四岗（C5 科研规划 / C6 科研情报 / C7 实施分析 / C8 独立反证与复现）的手工参考角色卡见 [科研角色参考](../prompts/research-roles.md)（手动引用，不经 `kit.py render` 自动拼装）。此目录仅保留固定基准回放，不规定所有研究都要两轮、打分或用留出集。运行中探索可在发行根执行 `python -I -B -X utf8 engineering-kit/0.4.5/kit/kit.py study` 和 `python -I -B -X utf8 engineering-kit/0.4.5/kit/kit.py explore`。
