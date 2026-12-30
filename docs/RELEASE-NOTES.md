# Synapse v0.4.5 · 发布说明 / Release notes

Synapse 能在本地创建工程，把任务整理成写明职责、允许改动的文件和验收条件的 Swarm 工单。您可以先用虚构任务生成工单、核对回执，再决定是否接入真实的智能体环境。

**使用前先读[许可第 10 条](../LICENSE)和[首页说明](../README.md)。** 确认当前工具、模型及自动回退均符合许可要求。

## 本地试用

将 `Synapse-v0.4.5.zip` 解压到原项目之外，准备 Python 3.10 或更高版本。请使用现有 Git 工作树和共享区之外的获准新路径。

- **[一句话配置](GUIDE.md#一句话配置)。** 按[首页提示](../README.md)让智能体按需只读查看获准的原项目内容，先说明建议模块、来源、排除项、目标目录、依赖和开销。默认提议离线总览、[本地更新](GUIDE.md#本地更新)及总控[记录明确的非私密决定](GUIDE.md#记录与查阅决定)。确认前应说明后续获准读取的文件和范围。您可以调整、拒绝或单次拒记。明确确认方案后才在原项目旁新建独立工程，安装模块、建立知识库并按需建立代码索引。配置后总控应报告后台状态，启用总览时发来本机链接。平时只需回到确认负责本项目的总控对话。新工程用法见 `docs/START-HERE.md`。原项目内不得新增、修改、覆盖或删除任何内容。
- **手动试用。** 在发行根打开 PowerShell，按[三步本地启动](GUIDE.md#3-步本地启动)操作。示例用 Python 和 `--no-git` 在套件旁新建 `Demo`（`basic` 工程）与 `Order`（工单），并回读工单，无需模型或账号。

回执只说明本地工单可读。示例不会自动派发任务、授予访问权限或证明任务已通过验收。保留原工程，参见[已有项目对照与迁移](START.md#乙已有项目对照与迁移)和[迁移说明](../legacy/MIGRATION.md)。

## 能做什么，如何核验

- **按需组装。** 可从 17 个模块和 6 个模块组中选择。使用[原生工具](../engineering-kit/0.4.5/kit/README.md)的 18 个命令或[双语工具](../supplements/bilingual/README.md)的 7 个命令时，请分别遵循各自的输入格式。可从[能力清单](CAPABILITIES.md)区分可执行工具、工作流程说明和外部依赖。
- **检查示例。** `kit.py test` 的范围为 `public_checks_only`。`memory-demo` 用合成样例验证流程，`score` 重放虚构轨迹。真实评测数据不随包提供，未执行的项目标记为 `not_run`，不能计入通过项。详见[验证说明](../engineering-kit/0.4.5/kit/TESTS.md)。
- **试用界面和图谱。** 可在本地打开[界面示例](../modules/uiux/demo/index.html)。包内提供 Bootstrap 5.3.3 CSS 和 Cytoscape.js 3.33.1。重新渲染图件须另备 Node.js、`playwright-core` 和浏览器。LaTeX、字体、智能体宿主及模型服务须按需配置。
- **接入前评估成本。** 相比只在一个聊天窗口完成任务，协调者拆分工作、子智能体各自读取上下文、复核与重试都可能增加模型调用和额度消耗。先用小任务核对工具权限、调用上限和停止条件。涉及 Google Antigravity 的任务须由非作者逐项核实引用与原始出处，见[来源审查](SOURCE-REVIEW.md)。

本地示例不能证明生产环境可靠性、模型效果或成本节省。安装模块、创建索引等操作可能写入文件。请先备份，并在隔离目录试用。**请自行评估并承担使用风险。**

## 分享前

AgentIkaros 有权许可的自有部分适用 [Synapse Restricted Source License 1.0](../LICENSE)。再分发时按第 4 条和第 10 条附完整英文许可，明确提示并传递使用限制。请保留[来源及归属](THIRD-PARTY.md#来源及归属)列出的版权、许可和必要声明。[第三方材料](THIRD-PARTY.md)保留独立权利和原许可。[设计署名](../engineering-kit/0.4.5/kit/architecture/CREDITS.md)限模板与架构图。另见[使用边界](GUIDE.md#许可与使用边界)和[中文译文](LICENSE.zh-CN.md)。

示例、能力清单和测量值仅供离线演示。发行包不含可登录身份、外部模型、真实业务数据或预配置的运行环境。

## 反馈

[Synapse 仓库](https://github.com/AgentIkaros/Synapse) · [GitHub Issues](https://github.com/AgentIkaros/Synapse/issues)

反馈问题时，请提供版本、操作系统、Python 版本、最小复现步骤、预期与实际结果。请用虚构数据替代真实内容，不要公开凭据、私人路径、完整日志、对话或未获授权的文件。

---

## Getting started with Synapse v0.4.5

Create a local project and turn a task into a Swarm work order with a named role, a list of files the worker may change and acceptance criteria. Try the synthetic example before connecting a live agent host.

**Before use, read [Section 10](../LICENSE) and [the README](../README.md).** Check your tools, models and automatic fallbacks against the license.

**Try it locally.** Extract `Synapse-v0.4.5.zip` outside the original project and use Python 3.10 or later. Choose authorized new paths outside Git worktrees and shared locations.

- **[Guided setup](GUIDE.md#一句话配置).** With the [home page prompt](../README.md), the agent may read authorized project files as needed. It must not create, change, overwrite or delete anything in the original project. Review the proposed modules, sources, exclusions, destination, dependencies and costs. The default plan offers an offline overview, [local updates](GUIDE.md#本地更新) and a coordinator who [records explicit, non-private decisions](GUIDE.md#记录与查阅决定). Review ongoing access. You may request changes, decline or skip individual entries. Only after you explicitly approve the plan does setup create a separate sibling project, install modules, build the knowledge base and index code as needed. Your coordinator should send you the local link when enabled and report monitoring status. Return to that same chat for follow-up. See `docs/START-HERE.md` in the new project.
- **[Manual trial](GUIDE.md#3-步本地启动).** Open PowerShell at the release root. The example uses Python with `--no-git` to create `Demo` (a `basic` project) and `Order` (a work order) alongside the kit. No account or model is needed. A receipt confirms only that the work order can be read locally. It does not dispatch, authorize or accept any work. Leave existing projects intact and [compare them separately](START.md#乙已有项目对照与迁移).

**Scope and limits.** Choose from 17 modules in 6 groups. The 18 native commands and 7 bilingual commands use separate input formats. [Public checks](../engineering-kit/0.4.5/kit/TESTS.md) use synthetic examples. Evaluations that need external data are marked `not_run` until separately executed. The examples do not establish production readiness, model quality or savings. A coordinator and multiple subagents may make more model calls and consume more quota than a single chat, particularly during review and retries. Set limits before connecting a live host. Tasks involving Google Antigravity require independent source verification by a reviewer other than the author.

Bootstrap 5.3.3 CSS and Cytoscape.js 3.33.1 are included. Rendering figures again requires Node.js, `playwright-core` and a browser. Supply your own LaTeX tools, fonts, host and model access as needed. Back up existing projects before installing modules or building indexes. **Use at your own risk.**

**Before sharing.** AgentIkaros applies the [Synapse Restricted Source License 1.0](../LICENSE) only to original material within their licensing authority. Under Sections 4 and 10, pass on the full English license, draw attention to the restrictions and carry them forward. Keep the [required notices and attributions](THIRD-PARTY.md#来源及归属). [Third-party rights and terms](THIRD-PARTY.md) remain independent. The [design credit](../engineering-kit/0.4.5/kit/architecture/CREDITS.md) covers the template and architecture diagram. See the [license overview](GUIDE.md#license-overview).

Examples, capability lists and measurements are for offline demonstration. The package includes no login credentials, external models, real operational data or preconfigured runtime.

[Synapse repository](https://github.com/AgentIkaros/Synapse) · [GitHub Issues](https://github.com/AgentIkaros/Synapse/issues)

When reporting a problem, include your operating system, Python and Synapse versions, a minimal reproduction and the expected and actual results. Use fictional data and omit credentials, personal paths, private conversations, raw logs and confidential files.
