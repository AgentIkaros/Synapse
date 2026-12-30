# 可选的 Google Antigravity 工程入口

本版离线示例将 Google Antigravity 与 Gemini 4 Neon Medium 配对，仅核对已明确授权的候选，限低风险、公开或合成任务。账户、付款、线上发布、真实对话、私有文件、最终独审不移交。沿用原写入所有权，先核在途。仅通过可核的角色、版本、工单和产物确认交接。

[模型说明](https://antigravity.google/docs/models/)将规划与执行的模型切换、独立智能体并发区分。它们不能自动证明独立审计。可选目录曾列出 Neon、Carbon、Helium、Hydrogen 和 Orchestrator 等入口，真实可用档位要由宿主逐项核实。该列表不触发派发。

[官方 CLI 参考](https://antigravity.google/docs/cli/reference/)将独立子命令与会话选项分开。[额度说明](https://antigravity.google/docs/cli/commands/usage/)描述的是额度组、剩余额度和重置时间。会话结果中的 input_tokens、output_tokens 或 total_tokens 不代表额度。若本机强制会话模式与只读子命令冲突，标记额度未知，停止该自动路径。禁止为了测试输入一段可能被当成模型提示的文字，不静默绕开本机约束。

这里的 demo 为纯离线策略示例。真实宿主还须确认两个额度窗口均完整、实际模型和支持工具、没有额外付费及该工单可用的授权。无这些证据不派发。

## 角色与入口边界

在本适配器目录运行 `python -I -B -X utf8 demo.py` 可单独检查离线示例。下列 `kit.py` 命令则从发行根下的 `engineering-kit/0.4.5/kit/` 运行。将 `<DIR>` 替换为套件外尚不存在的获准目录。

- **原生支持**：`python -I -B -X utf8 kit.py render agy --role executor` / `python -I -B -X utf8 kit.py init agy "<DIR>"`（仅限 `executor` 执行岗）与工单样例 [study-agy](../../assign/examples/)。
- **手动替代**：若需在获准的公开/低风险项目中使用其他通用角色卡（[总控](../../prompts/coordinator.md)、[规划](../../prompts/planner.md)、[科研四岗](../../prompts/research-roles.md)），须由总控手工组合 `COMMON.md`、`adapters/agy/PROMPT.md` 与对应角色卡，不能经 `kit.py render agy --role <非executor>` 生成。
- **未支持**：账户、付款、线上发布、私有文件与最终独立审计（[独审卡](../../prompts/reviewer.md)）不通过本适配器移交。
