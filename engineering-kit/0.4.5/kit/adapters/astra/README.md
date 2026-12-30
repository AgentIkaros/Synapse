# Astra 6.3 离线适配器

将 [PROMPT.md](PROMPT.md) 叠加在公共任务卡之后。仅用于有明确结束目标的执行场景。只读问题不转为修改任务。profile 是候选能力声明，工具默认串行属于项目选择。未切换模型、档位、权限、唤醒或费用设置。

## 入口选择（2026-12-18 核对）

| 入口 | 适用条件与确认方法 |
|---|---|
| [ChatGPT 桌面端](https://learn.chatgpt.com/docs/long-running-work?surface=app) | 支持 Persistent 的模型上，/goal 和 /persistent 均进入 Persistent，可没有独立目标行。全局开关仅使入口可选。核对发送后该会话本次请求的实际模式。此时推理档位固定，不能当作手选 Max 对照。 |
| [Codex Goal](https://learn.chatgpt.com/docs/long-running-work?surface=app) | 桌面不支持 Persistent 时、交互 CLI 或 IDE 支持 Goal 时，核对目标进度行或原生工具回读。既有暂停或其他目标交原协调人处理。具体以现场能力为准。 |
| [Responses API beta](https://developers.openai.com/api/docs/guides/persistent-reasoning) | 单独接入时才涉及 reasoning.experimental.persistent.deadline，此处沿用离线示例记录的 24h、托管 clock 和留空 effort 条件，实际可用性与限制需在接入时核对。排队占用时限，可能增加费用。该时限不代表必须跑满，API 回包不能证明桌面已开启。此包不发请求。 |

[Astra 提示指南](https://developers.openai.com/api/docs/guides/latest-model?model=gpt-6.3-astra#prompting-best-practices) 建议保留必要输出约定，固定任务和推理设置逐项评估删减。先固定普通同档位比较提示词，单列 Persistent 的成本和结果。不要把运行时间、文本长短或策略单测通过率换算成模型收益。

## 复跑

在本目录运行 `python -I demo.py`。仅依赖 Python 3.10 标准库，末行给出合成分类计数。任一预期不符以非零码退出。

demo 输入为宿主归一化的虚构状态。surface 代表已查明的入口，task 代表目标与版本的绑定，session 代表当前会话。宿主须独立确认状态来源、时效和版本，示例没有鉴权能力，也不能直接接收用户文本作为回执。ready 仅代表可以请求启动。即使 active 也只表示模式已启用。无权限标记只针对当前步骤，止损针对本次运行。无模型、原生会话、唤醒、API 或目标端实测。
