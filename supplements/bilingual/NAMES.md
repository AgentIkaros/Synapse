# Synapse 0.4.5 · 中英名称对照 / Bilingual Glossary

<!-- synapse-restricted-license:start -->
**许可结构。** 这是一份连续编号第 1–11 条的独立限制性源码许可：第 1–9 条保持 Apache License 2.0 的原有顺序，未受影响的英文句段沿用原文，仅在必要处作最小衔接；第 10 条列明禁用主体和行为，第 11 条规定违禁后果与恢复。本许可不等同于 Apache License 2.0，不提供并列或备选授权；中文为同序的非官方全译。合格用户的使用、修改、商用、收费分发和支持等一般权利及原有义务保留；指定集团的现有和未来全部产品、服务、模型、工具及智能体运行框架（Agent Harness）均在禁用技术定义内，不限品牌；框架换独立模型、独立框架接禁用模型均不豁免，未采用受禁组件的独立兼容技术不因此受禁。再分发依第 4 条的通用义务及新增传递段、并结合第 10.8 条，转交完整英文许可、提示第 10 条并向下游传递限制及适用声明；第三方原许可不变。本许可不为普通合格用户本地合规使用增设账号、审批或资格检查；项目守卫与外部功能配置另按说明。

**License structure.** This is one continuous, independent restricted source license numbered 1–11. Sections 1–9 retain the order of Apache License 2.0; unaffected English passages are retained verbatim, with only necessary connecting changes. Section 10 specifies excluded entities and prohibited conduct; section 11 governs the consequences and restoration. This is not Apache License 2.0 and offers no parallel or alternative grant. The Chinese text is an unofficial full translation in the same order. Eligible users retain the general rights and duties, including use, modification, commercial use, paid redistribution and support. Excluded technology includes all the specified group's present and future products, services, models, tools and agent harnesses, regardless of branding. An independent model does not permit an excluded harness, nor an independent harness an excluded model; independently compatible technology without excluded components remains available. Section 4 retains the general redistribution duties and adds requirements to carry the complete English license, draw attention to section 10 and pass restrictions downstream, as cross-referenced by section 10.8. Third-party licenses remain unchanged. The license adds no account, approval or eligibility-check process for compliant local use; project guards and external-feature configuration still apply as documented.

**限制性源码许可**：Synapse Restricted Source License 1.0 / Synapse 限制性源码许可 1.0，标识 `LicenseRef-Synapse-Restricted-1.0`。英文完整条文见 [LICENSE](../../LICENSE)；中文同序对照见 [LICENSE.zh-CN.md](../../docs/LICENSE.zh-CN.md)。这是连续第 1–11 条共同适用的独立限制性源码许可，不等同于标准 Apache License 2.0，不提供并列授权。

**使用限制**：第 10 条禁止第 1 条定义的指定公司及其关联企业，以及代表其或为其利益行事者使用、参考本项目或从中获益。其他合格用户按本次处理本项目的方式判断：不得借禁用技术读取、处理、驱动或监控本项目，不得向禁用方或禁用技术提供项目材料、相关数据、访问权限或操作，包括经第三方工具、额度、嵌入调用或已启用回退转送；只读一次也不例外。仅在无关项目使用、曾使用、购买、持有账户、安装软件或平台支持未使用选项，本身不使用户失去资格；本次采用独立工具/模型且无禁用技术路径时，可按完整许可使用及合规商用并取得收益。针对该集团及代表该集团或为其利益行事者的禁令及其他条款仍适用；真实违禁后的终止及恢复依第 11 条处理，须具备资格并取得相应各授权方的明确书面同意，切换工具不自动恢复；其他通用义务仍按相应条款适用。使用前应逐项核对许可全文，不得仅凭本摘要推断授权；本页不提供外部接入或调用指令。

**独立第三方许可**：第三方代码、资料及商标仍按其原有许可和权利范围处理，应保留各自版权、许可、免责与来源说明。根许可不改写第三方许可，单项第三方许可也不授权使用整个项目。

AgentIkaros 已对其有权许可的本项目自有部分，在 v0.4.5 正式采纳本许可。第三方及独立权利和原许可不变；本摘要不替代完整条文，也不另设授权或限制。

AgentIkaros has formally adopted this license for v0.4.5 for the project-owned portions that AgentIkaros is entitled to license. Copyright holder for those portions: AgentIkaros. Independent third-party rights and licenses remain unchanged. This is one independent restricted source license with continuous sections 1–11, not a parallel standard Apache License 2.0 grant. Section 10 excludes the company group defined in section 1, and anyone acting on their behalf or for their benefit, from using, studying or benefiting from this project. For other eligible users, the restriction concerns each use of this project, not unrelated work. The project must not be read, processed, operated or monitored through excluded technology, or provided to excluded recipients through third-party tools, credits, embedded calls or enabled fallbacks; even a single read-only call is prohibited. Past or present use for unrelated work, purchases, accounts, installed software or supported but unused options do not themselves remove eligibility. Independent tools and models, lawful commercial use and resulting income remain permitted when this project's use is independent and all other conditions are met. Section 11 requires eligibility and explicit written consent from each relevant grantor to restore terminated rights; switching tools does not automatically restore them. Other general duties remain governed by their respective provisions. Read the full license before use. Third-party licenses remain independent. This summary does not alter the rights and limits in the full license or provide access to external services.
<!-- synapse-restricted-license:end -->

岗位说明职责，工单角色决定本轮指引。配置和命令请使用原标识。  
Post titles describe responsibilities. Packet roles determine the instructions. Use the original identifiers in commands and configuration.

[岗位](#posts) · [工单](#orders) · [命令](#commands) · [技能和工具](#skills) · [术语](#terms) · [使用说明](GUIDE.md)

<a id="posts"></a>
## 十个岗位 / Project posts

| 岗位 | 中文职称 | English title | 职责 / Responsibilities |
| --- | --- | --- | --- |
| P0 | 项目总控 | Project Lead | 对齐目标、协调分工、收证与汇总。 Clarify goals, assign work and consolidate evidence. |
| P1 | 系统架构师 | Systems Architect | 梳理领域约束，定义接口契约。 Identify domain constraints and define interface contracts. |
| P2 | 视觉与交互设计师 | Visual and Interaction Designer | 设计视觉状态和交互原型。 Prototype visual states and interactions. |
| P3 | 前端工程师 | Frontend Engineer | 实现页面并对接接口。 Build user interfaces and integrate APIs. |
| P4 | 后端工程师 | Backend Engineer | 实现服务、数据处理和错误处理。 Build services and handle data and errors. |
| P5 | 集成工程师 | Integration Engineer | 合并同版构件并检查兼容性。 Integrate matching components and check compatibility. |
| P6 | 测试工程师 | Test Engineer | 运行用例和反例，记录同版证据。 Run tests and record version-specific evidence. |
| P7 | 独立审查人 | Independent Reviewer | 由非作者审查同版证据并提出退修意见。 Review evidence for the same version as a non-author and request revisions as needed. |
| P8 | 授权核对员 | Authorization Reviewer | 仅核对既有授权与限制，不签发授权。 Verify existing authorization, scope and restrictions. Cannot grant or extend authorization. |
| P9 | 发布协调员 | Release Coordinator | 仅在独审通过且授权适用时协调交付并核对回执。 Coordinate delivery only after independent review has passed and authorization has been verified. Confirm receipt. |

P8、P9 由包外责任人承担，没有制单入口。P8 不签发授权。P9 不得绕过独立审查或授权。  
P8 and P9 operate outside this tool. P8 cannot grant permission. P9 requires a passed independent review and applicable authorization.

<a id="orders"></a>
## 四类工单 / Work order types

| 岗位 | 工单类型 / Work order type | 工单角色 / Packet role | request.role | role | effort |
| --- | --- | --- | --- | --- | --- |
| P0 | 协调工单 / Coordination | 协调人 / Coordinator | `orchestrate` | `coordinator` | `max` |
| P1 | 规划工单 / Planning | 规划人 / Planner | `architecture` | `planner` | `max` |
| P2–P6 | 执行工单 / Execution | 执行人 / Task Assignee | `execute` | `executor` | `medium` |
| P7 | 独立审查工单 / Independent Review | 独立审查人 / Independent Reviewer | `audit` | `reviewer` | `max` |

例如，P5 是集成工程师。配置使用 execute，工单记录 executor。独立来源审查人由 execution.reviewer 指定。四类工单只要经过 Google Antigravity 都须指定，不能仅凭 P7 岗位认定已完成来源审查。  
For example, P5 is an Integration Engineer. The request uses execute and the packet records executor. Every work order involving Google Antigravity requires an Independent Source Reviewer. A P7 assignment alone does not establish that sources were checked.

<a id="commands"></a>
## 七个命令 / Commands

| 命令 | 中文 | English | 用途 / Purpose |
| --- | --- | --- | --- |
| `nodes` | 列出节点 | List workflow nodes | 查看可选岗位、必选动作和选项。 Show posts, required actions and options. |
| `lint` | 批量检查工单 | Validate a batch of work orders | 检查字段和写入冲突。 Check fields and conflicting writes. |
| `prepare` | 准备工单 | Prepare a work order | 写入新的本地目录，不派发。 Create a new local folder without dispatching work. |
| `readback` | 读回核验 | Verify a saved work order | 核对工单及随单材料，不代表已接手。 Check the order and its files without acknowledging acceptance. |
| `issue` | 问题分流 | Triage an issue | 判断处理路径，可选本地记录，不发送。 Classify an issue and optionally record it locally. Nothing is sent. |
| `review-plan` | 生成来源审查表 | Create a source review form | 输出待填写的逐项审查表。 Generate a blank form for the reviewer. |
| `gate` | 校验审查记录 | Validate a review record | 检查记录及可计算条件，不批准发布。 Check the record against automated rules without authorizing release. |

<a id="skills"></a>
## 动作、技能与工具 / Actions, skills and tools

每个动作列出所需的技能卡或工具。技能卡与对应动作共用展示名。破折号表示无需附加材料。  
A skill card shares its action’s display name. A dash means no additional material is required.

| 动作 ID | 中文 | English | 技能卡或工具 / Skill or tool |
| --- | --- | --- | --- |
| `read` | 查阅决策 | Decision Lookup | [`kb-read`](kit/skills/cards/kb-read/SKILL.md) |
| `note` | 记录决策 | Decision Logging | [`kb-note`](kit/skills/cards/kb-note/SKILL.md) |
| `transfer` | 任务交接与恢复 | Task Handoff and Recovery | [`handover`](kit/skills/cards/handover/SKILL.md) |
| `split` | 分工与拟单 | Task Breakdown and Assignment Planning | [`dispatch`](kit/skills/cards/dispatch/SKILL.md) · `order-check` |
| `fields` | 工单字段检查 | Work Order Field Check | `order-check` |
| `plan-paper` | 论文分工 | Manuscript Planning | [`paper-writing-pipeline`](kit/skills/cards/paper-writing-pipeline/SKILL.md) |
| `paper` | 论文起草 | Manuscript Drafting | [`academic-paper-draft`](kit/skills/cards/academic-paper-draft/SKILL.md) |
| `design` | 接口设计 | Interface Design | `interfaces` |
| `monitor` | 实验监测 | Experiment Monitoring | `method` |
| `verify` | 独立复核 | Independent Verification | `method` |
| `protocol` | 研究方案核对 | Research Protocol Check | `method` |
| `plain` | 常规任务 | General Task | — |

| 工具 ID | 中文 | English |
| --- | --- | --- |
| `method` | 工作协议 | Workflow Protocol |
| `interfaces` | 接口表 | Interface Reference |
| `order-check` | 工单检查器 | Work Order Validator |

<a id="terms"></a>
## 重要术语 / Key terms

| 中文 | English | 标识 / Identifier | 说明 |
| --- | --- | --- | --- |
| 系列名 | Series name | `Synapse` | 意为突触。工具版本 0.4.5，工作流 V9.1。 |
| 多智能体协作 | Multi-agent collaboration | `Swarm` | 协作方式，工单不自动启动智能体。 |
| 执行渠道 | Execution channel | `execution.channels` | Google Antigravity 用 `agy` 登记，混用也要独立审查。 |
| 工单 | Work order | `ORDER.json` | 机器可读的任务和绑定信息。 |
| 随单指引 | Work instructions | `AGENTS.md` | 供接手人阅读。 |
| 工单包 | Work packet | `work-packet/2` | 工单、指引及本轮需要的材料。 |
| 岗位 | Post | `post` | P0 至 P9，只有 P0 至 P7 可制单。 |
| 工单角色 | Packet role | `role` | 协调、规划、执行或独立审查，区别于请求值。 |
| 能力记录 | Capability records | `capabilities` | 宿主提供的版本、工具、配额和有效期。 |
| 既有授权快照 | Permission snapshot | `grant` | 供核对，不能由工具签发。 |
| 推理投入档位 | Reasoning effort | `effort` | 演练配置，不会调整实际模型。 |
| 本轮绑定 | Work order binding | `binding` | project、target、task、round、version 等字段须匹配。 |
| 可用资源 | Available resources | `available` | 本轮可用的技能和工具。 |
| 工作范围 | Scope | `scope` | 约束输入、写入、作者和可用资源。 |
| 只读 | Read-only | `read_only` | 不得新增写入。 |
| 可读输入 | Readable inputs | `readable_inputs` | 本轮可读文件。 |
| 冻结输入 | Frozen inputs | `frozen_inputs` | 保持原样的输入。 |
| 可写产物 | Writable outputs | `writable_outputs` | 限定执行人的输出路径。 |
| 材料已准备 | Prepared | `prepared` | 不表示已接手或已执行。 |
| 等待资源 | Waiting for resources | `waiting` | 缺少必需技能或工具。 |
| 本地读回 | Local readback verification | `local-readback` | 本地一致性核验，不等于远端回执。 |
| 问题通知 | Issue notice | `input-notice/1` | 本地问题分类与上报路径。 |
| 独立来源审查人 | Independent Source Reviewer | `execution.reviewer` | 按工单指定，须独立于作者和执行人。经过 Google Antigravity 时必填，不要求由 P7 工单执行。 |
| 来源审查 | Source review | `source_review` | 逐项核查原始来源与支持程度。无引用也查漏引。 |
| 审查记录完整 | Review record complete | `review-record-complete` | 不能证明语义真实或许可适用。 |
| 已拒绝 | Refused | `refused` | 检查失败，先核对原因。 |
| 已核验回执 | Verified acknowledgment | `ACK_VERIFIED` | 本地恢复演练中的已核验回执。 |
| 仅对账 | Reconciliation only | `RECONCILE_ONLY` | 结果未明，先查原记录核实，不自动重试。 |
| 工单绑定规则 | Work order rules | `work-guide/1` | 动作、技能和岗位的对应关系。 |
| 工作流视图 | Workflow view | `workflow-view/1` | 节点、连接和方法的定义。 |
