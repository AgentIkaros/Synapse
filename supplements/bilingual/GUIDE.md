# 工单与回执 / Work Orders and Receipts

<!-- synapse-restricted-license:start -->
**许可结构。** 这是一份连续编号第 1–11 条的独立限制性源码许可：第 1–9 条保持 Apache License 2.0 的原有顺序，未受影响的英文句段沿用原文，仅在必要处作最小衔接；第 10 条列明禁用主体和行为，第 11 条规定违禁后果与恢复。本许可不等同于 Apache License 2.0，不提供并列或备选授权；中文为同序的非官方全译。合格用户的使用、修改、商用、收费分发和支持等一般权利及原有义务保留；指定集团的现有和未来全部产品、服务、模型、工具及智能体运行框架（Agent Harness）均在禁用技术定义内，不限品牌；框架换独立模型、独立框架接禁用模型均不豁免，未采用受禁组件的独立兼容技术不因此受禁。再分发依第 4 条的通用义务及新增传递段、并结合第 10.8 条，转交完整英文许可、提示第 10 条并向下游传递限制及适用声明；第三方原许可不变。本许可不为普通合格用户本地合规使用增设账号、审批或资格检查；项目守卫与外部功能配置另按说明。

**License structure.** This is one continuous, independent restricted source license numbered 1–11. Sections 1–9 retain the order of Apache License 2.0; unaffected English passages are retained verbatim, with only necessary connecting changes. Section 10 specifies excluded entities and prohibited conduct; section 11 governs the consequences and restoration. This is not Apache License 2.0 and offers no parallel or alternative grant. The Chinese text is an unofficial full translation in the same order. Eligible users retain the general rights and duties, including use, modification, commercial use, paid redistribution and support. Excluded technology includes all the specified group's present and future products, services, models, tools and agent harnesses, regardless of branding. An independent model does not permit an excluded harness, nor an independent harness an excluded model; independently compatible technology without excluded components remains available. Section 4 retains the general redistribution duties and adds requirements to carry the complete English license, draw attention to section 10 and pass restrictions downstream, as cross-referenced by section 10.8. Third-party licenses remain unchanged. The license adds no account, approval or eligibility-check process for compliant local use; project guards and external-feature configuration still apply as documented.

**限制性源码许可**：Synapse Restricted Source License 1.0 / Synapse 限制性源码许可 1.0，标识 `LicenseRef-Synapse-Restricted-1.0`。英文完整条文见 [LICENSE](../../LICENSE)；中文同序对照见 [LICENSE.zh-CN.md](../../docs/LICENSE.zh-CN.md)。这是连续第 1–11 条共同适用的独立限制性源码许可，不等同于标准 Apache License 2.0，不提供并列授权。

**使用限制**：第 10 条禁止第 1 条定义的指定公司及其关联企业，以及代表其或为其利益行事者使用、参考本项目或从中获益。其他合格用户按本次处理本项目的方式判断：不得借禁用技术读取、处理、驱动或监控本项目，不得向禁用方或禁用技术提供项目材料、相关数据、访问权限或操作，包括经第三方工具、额度、嵌入调用或已启用回退转送；只读一次也不例外。仅在无关项目使用、曾使用、购买、持有账户、安装软件或平台支持未使用选项，本身不使用户失去资格；本次采用独立工具/模型且无禁用技术路径时，可按完整许可使用及合规商用并取得收益。针对该集团及代表该集团或为其利益行事者的禁令及其他条款仍适用；真实违禁后的终止及恢复依第 11 条处理，须具备资格并取得相应各授权方的明确书面同意，切换工具不自动恢复；其他通用义务仍按相应条款适用。使用前应逐项核对许可全文，不得仅凭本摘要推断授权；本页不提供外部接入或调用指令。

**独立第三方许可**：第三方代码、资料及商标仍按其原有许可和权利范围处理，应保留各自版权、许可、免责与来源说明。根许可不改写第三方许可，单项第三方许可也不授权使用整个项目。

AgentIkaros 已对其有权许可的本项目自有部分，在 v0.4.5 正式采纳本许可。第三方及独立权利和原许可不变；本摘要不替代完整条文，也不另设授权或限制。

AgentIkaros has formally adopted this license for v0.4.5 for the project-owned portions that AgentIkaros is entitled to license. Copyright holder for those portions: AgentIkaros. Independent third-party rights and licenses remain unchanged. This is one independent restricted source license with continuous sections 1–11, not a parallel standard Apache License 2.0 grant. Section 10 excludes the company group defined in section 1, and anyone acting on their behalf or for their benefit, from using, studying or benefiting from this project. For other eligible users, the restriction concerns each use of this project, not unrelated work. The project must not be read, processed, operated or monitored through excluded technology, or provided to excluded recipients through third-party tools, credits, embedded calls or enabled fallbacks; even a single read-only call is prohibited. Past or present use for unrelated work, purchases, accounts, installed software or supported but unused options do not themselves remove eligibility. Independent tools and models, lawful commercial use and resulting income remain permitted when this project's use is independent and all other conditions are met. Section 11 requires eligibility and explicit written consent from each relevant grantor to restore terminated rights; switching tools does not automatically restore them. Other general duties remain governed by their respective provisions. Read the full license before use. Third-party licenses remain independent. This summary does not alter the rights and limits in the full license or provide access to external services.
<!-- synapse-restricted-license:end -->

[中英名称对照 / Bilingual Glossary](NAMES.md)

## 命令 / Commands

按[准备演练目录](README.md#准备演练目录)进入套件外演练副本的 `supplements/bilingual/` 后再运行命令，创建的工单和可选队列也只放在获准的练习位置。`gate` 允许单份回填报告最大 4 MiB，其他输入文件各限 64 KiB。详见[审查记录与拆单](REVIEW.md#用自己的记录复核)。

| 命令 | 中文 | English | 用途 / Purpose |
| --- | --- | --- | --- |
| `nodes` | 列出节点 | List workflow nodes | 查看可选岗位、必选动作和选项。 Show posts, required actions and options. |
| `lint` | 批量检查工单 | Validate a batch of work orders | 检查字段和写入冲突。 Check fields and conflicting writes. |
| `prepare` | 准备工单 | Prepare a work order | 写入新的本地目录，不派发。 Create a new local folder without dispatching work. |
| `readback` | 读回核验 | Verify a saved work order | 核对工单及随单材料，不代表已接手。 Check the order and its files without acknowledging acceptance. |
| `issue` | 问题分流 | Triage an issue | 判断处理路径，可选本地记录，不发送。 Classify an issue and optionally record it locally. Nothing is sent. |
| `review-plan` | 生成来源审查表 | Create a source review form | 输出待填写的逐项审查表。 Generate a blank form for the reviewer. |
| `gate` | 校验审查记录 | Validate a review record | 检查记录及可计算条件，不批准发布。 Check the record against automated rules without authorizing release. |

## 输入文件

| 文件 | 由谁准备 | 检查重点 |
|---|---|---|
| [host.json](examples/host.json) | 协调人模拟宿主 | request、grant、capabilities、now 四项必须齐全。演练时钟为 1000，不能证明现实授权仍有效 |
| [job.json](examples/job.json) | 协调人 | project、target、task、round、version 标识本轮，另填 node、post、options、actor、profile 和 [execution](REVIEW.md) |
| [scope.json](examples/scope.json) | 协调人 | binding 与 job 逐字段相同。authors 为原作者。available 是本轮可用的指引和工具名 |
| [issue.json](examples/issue.json) | 报告问题的一方 | 使用相同 binding。读写事件给出相对路径，其他事件 path 取 null |
| [batch.json](examples/batch.json) | 分工负责人 | 中文工单数组。用于检查同批字段、写入冲突、只读约束与删减上限。独立于单张工单命令 |

先运行 `nodes` 选定节点。用 [绑定表](kit/assign/bindings.json) 查 required 与 options 对应的 skills 和 tools，列入 available。只用本步所需项。没有 posts 的节点仅用于描述流程。

| 岗位 | 工单类型 / Work order type | 工单角色 / Packet role | request.role | role | effort |
| --- | --- | --- | --- | --- | --- |
| P0 | 协调工单 / Coordination | 协调人 / Coordinator | `orchestrate` | `coordinator` | `max` |
| P1 | 规划工单 / Planning | 规划人 / Planner | `architecture` | `planner` | `max` |
| P2–P6 | 执行工单 / Execution | 执行人 / Task Assignee | `execute` | `executor` | `medium` |
| P7 | 独立审查工单 / Independent Review | 独立审查人 / Independent Reviewer | `audit` | `reviewer` | `max` |

修改示例时一并更新 grant 的请求字段、capabilities 中的 effort 及 scope 的 binding。配置 local / generic / 1 只代表模拟环境。检查器要求有唯一匹配、仍在演练有效期内的能力记录。P8 授权核对员（Authorization Reviewer）仅核对已有授权，不签发授权。P9 发布协调员（Release Coordinator）负责核对交付条件和回执。两者均由包外责任人承担，没有制单入口。

例如 E04 分工与拟单需要 dispatch 和 order-check，E05 接口设计需要 interfaces。E26 的 P5 不加选项时无需技能卡。E07 独立复核需要 method，须只读且与所有作者独立。

## 范围和问题

- access 中的 readable_inputs 是可读清单，frozen_inputs 标识冻结项，writable_outputs 只可分配给执行人。只读或复核时将写入清单设为空。parent 指向直属协调人。parent_inputs 不进入下发材料。
- 缺 access 的旧单没有新增文件范围。路径按项目相对文件名校验。协调人需另核实际路径、链接、权限撤销、写入人和跨批冲突。仅对可信的本地文件与独占目录运行，勿将程序当作隔离环境。
- 对同一问题重复运行 issue 时，可在命令末尾加 `--queue notices`。先自行建好空的 notices 目录。首次返回 recorded，再次返回 same-notice。不同问题使用不同 issue_id。队列只在本地保存，不发消息。
- unknown_result 要查原回执，不可据此重试。stop 或 align 要暂停所指范围。等待能力时返回 waiting，程序不会写出半套指引。
- 退出码 0 表示检查或事件分类完成，包括需要暂停的事件。1 表示缺能力、批检查未通过或队列记录需对账。2 表示参数、输入、读回或来源审查被拒。先查看结果字段再决定后续步骤。

## 状态的含义

prepared 表示材料已准备。即使读回成功也没有证明接手。事件 key 用于本地去重，不能验证身份或来源。演练输入可自行编辑，不可从示例推断真实权限。请只使用虚构或获准脱敏的数据。
