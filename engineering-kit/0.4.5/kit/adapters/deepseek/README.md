# DeepSeek Flash 1214 工程适配器

仅供隔离评估。宿主先加载共用约束，再附加 [PROMPT.md](PROMPT.md)，最后交付已脱敏的工程任务卡。若脱敏会改变精确目标或授权含义，暂停该部分，回原协调人。回退时移除这一层并恢复原模板。本目录没有部署或联网入口。

## 复测

本目录执行 `python -I demo.py`，需要 Python 3.10+ 标准库。脚本读取 [profile.json](profile.json) 和提示词，构造 Chat Completions 非流式 JSON 请求，使用预置的两个只读调用做离线测试。只测本层，不测试共用约束加载。退出码 0 表示六组测试通过，失败返回非零。改动 transport 无法启用联网。

- 两个合成键分别对应 7 和 11。回执倒序到达时，按调用 ID 还原，核对键和值。缺项、重复、陌生 ID、错配和值不符均拒绝，绝不补造回执。真实工具不能靠此样例认证结果。
- 宿主默认串行分批。即使请求并行，宿主能力未确认仍按单项分批。请求标记和宿主确认标记都严格为布尔值 True 才合并两个独立查询。字符串、数字、容器及缺失确认均保留串行。此例测分批计划，不产生真实并发。未验证生产幂等、跨轮恢复、流式分片、SDK 或独立执行端客户端。
- 思考模式带工具时保留完整 assistant 消息，连未调用工具的轮次也检查协议字段。测试只用合成占位值，不记录或打印思考内容。若实际宿主不能安全保留字段，应在新任务选择经验证的非思考模式或停在未接入状态，不可为旧轮补造字段。

## 公开依据与取舍（2026-12-18 UTC）

| 依据 | 工程处理 |
| --- | --- |
| [官方 API 入口](https://api-docs.deepseek.com/) 与 [模型表](https://api-docs.deepseek.com/quick_start/pricing/) | 本版离线示例中 `deepseek-flash` 对应 DeepSeek-V4.1-Flash-1214。此处沿用核对时记录的标称上下文 1M、最大输出 384K，当前上限需在接入时复核。profile 的 version 记录核对快照，不能锁定别名或证明某次服务端版本。对照实验另记实际版本证据和统一预算。 |
| [1214 发布说明](https://api-docs.deepseek.com/news/news261214/) 与 [Chat Completions](https://api-docs.deepseek.com/api/create-chat-completion/) | 官方介绍并行工具调用。本次在该接口文档未查到 `parallel_tool_calls` 参数，故不透传。仅由宿主决定哪些任务可同时执行。未开放 Computer Use。 |
| [思考模式](https://api-docs.deepseek.com/guides/thinking_mode/) 与 [工具调用](https://api-docs.deepseek.com/guides/tool_calls/) | 本版示例启用思考并指定 `high`，不修改用户配置。此处记录的 low/high/max 和 medium 映射 high 需按接入时的接口文档复核，跨模型不能据同名档位推定等价。思考模式带 tools 时后续请求需完整回传 reasoning_content。示例直接构造 HTTP 请求体，若使用 OpenAI Python SDK，thinking 按文档置于 extra_body。 |

仅验证合成协议处理。API 上限、并行性能、真实执行端版本、工具权限、延迟、费用、模型质量均未实测。若以后获批实接，先固定同一合成任务、宿主和预算，核版本与串行对照，再单独比较并行。超时只核状态。

## 角色与入口边界

运行下列 `kit.py` 命令前，从适配器目录切换到发行根下的 `engineering-kit/0.4.5/kit/`。将 `<DIR>` 替换为套件外尚不存在的获准目录。

- **原生支持**：`python -I -B -X utf8 kit.py render deepseek --role executor` / `python -I -B -X utf8 kit.py init deepseek "<DIR>"`（仅限 `executor` 执行岗）与工单样例 [study-flash](../../assign/examples/)。
- **手动替代**：实际向独立执行端派发隔离执行任务时，按 [独立执行端 任务书模板](../../../../../user-level/agent-kit/dsh/TASK_template.md) 手工封装脱敏任务，并按需手动附带 [执行卡](../../prompts/executor.md) 或 [科研四岗](../../prompts/research-roles.md) 的对应节。
- **未支持**：`kit.py render deepseek` 不支持 `coordinator` / `planner` / `reviewer`（传入即拒绝），总控编排、复杂架构与最终独立审计不经本适配器承接。
