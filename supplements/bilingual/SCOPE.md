# 组件范围和许可状态

<!-- synapse-restricted-license:start -->
**许可结构。** 这是一份连续编号第 1–11 条的独立限制性源码许可：第 1–9 条保持 Apache License 2.0 的原有顺序，未受影响的英文句段沿用原文，仅在必要处作最小衔接；第 10 条列明禁用主体和行为，第 11 条规定违禁后果与恢复。本许可不等同于 Apache License 2.0，不提供并列或备选授权；中文为同序的非官方全译。合格用户的使用、修改、商用、收费分发和支持等一般权利及原有义务保留；指定集团的现有和未来全部产品、服务、模型、工具及智能体运行框架（Agent Harness）均在禁用技术定义内，不限品牌；框架换独立模型、独立框架接禁用模型均不豁免，未采用受禁组件的独立兼容技术不因此受禁。再分发依第 4 条的通用义务及新增传递段、并结合第 10.8 条，转交完整英文许可、提示第 10 条并向下游传递限制及适用声明；第三方原许可不变。本许可不为普通合格用户本地合规使用增设账号、审批或资格检查；项目守卫与外部功能配置另按说明。

**License structure.** This is one continuous, independent restricted source license numbered 1–11. Sections 1–9 retain the order of Apache License 2.0; unaffected English passages are retained verbatim, with only necessary connecting changes. Section 10 specifies excluded entities and prohibited conduct; section 11 governs the consequences and restoration. This is not Apache License 2.0 and offers no parallel or alternative grant. The Chinese text is an unofficial full translation in the same order. Eligible users retain the general rights and duties, including use, modification, commercial use, paid redistribution and support. Excluded technology includes all the specified group's present and future products, services, models, tools and agent harnesses, regardless of branding. An independent model does not permit an excluded harness, nor an independent harness an excluded model; independently compatible technology without excluded components remains available. Section 4 retains the general redistribution duties and adds requirements to carry the complete English license, draw attention to section 10 and pass restrictions downstream, as cross-referenced by section 10.8. Third-party licenses remain unchanged. The license adds no account, approval or eligibility-check process for compliant local use; project guards and external-feature configuration still apply as documented.

**限制性源码许可**：Synapse Restricted Source License 1.0 / Synapse 限制性源码许可 1.0，标识 `LicenseRef-Synapse-Restricted-1.0`。英文完整条文见 [LICENSE](../../LICENSE)；中文同序对照见 [LICENSE.zh-CN.md](../../docs/LICENSE.zh-CN.md)。这是连续第 1–11 条共同适用的独立限制性源码许可，不等同于标准 Apache License 2.0，不提供并列授权。

**使用限制**：第 10 条禁止第 1 条定义的指定公司及其关联企业，以及代表其或为其利益行事者使用、参考本项目或从中获益。其他合格用户按本次处理本项目的方式判断：不得借禁用技术读取、处理、驱动或监控本项目，不得向禁用方或禁用技术提供项目材料、相关数据、访问权限或操作，包括经第三方工具、额度、嵌入调用或已启用回退转送；只读一次也不例外。仅在无关项目使用、曾使用、购买、持有账户、安装软件或平台支持未使用选项，本身不使用户失去资格；本次采用独立工具/模型且无禁用技术路径时，可按完整许可使用及合规商用并取得收益。针对该集团及代表该集团或为其利益行事者的禁令及其他条款仍适用；真实违禁后的终止及恢复依第 11 条处理，须具备资格并取得相应各授权方的明确书面同意，切换工具不自动恢复；其他通用义务仍按相应条款适用。使用前应逐项核对许可全文，不得仅凭本摘要推断授权；本页不提供外部接入或调用指令。

**独立第三方许可**：第三方代码、资料及商标仍按其原有许可和权利范围处理，应保留各自版权、许可、免责与来源说明。根许可不改写第三方许可，单项第三方许可也不授权使用整个项目。

AgentIkaros 已对其有权许可的本项目自有部分，在 v0.4.5 正式采纳本许可。第三方及独立权利和原许可不变；本摘要不替代完整条文，也不另设授权或限制。

AgentIkaros has formally adopted this license for v0.4.5 for the project-owned portions that AgentIkaros is entitled to license. Copyright holder for those portions: AgentIkaros. Independent third-party rights and licenses remain unchanged. This is one independent restricted source license with continuous sections 1–11, not a parallel standard Apache License 2.0 grant. Section 10 excludes the company group defined in section 1, and anyone acting on their behalf or for their benefit, from using, studying or benefiting from this project. For other eligible users, the restriction concerns each use of this project, not unrelated work. The project must not be read, processed, operated or monitored through excluded technology, or provided to excluded recipients through third-party tools, credits, embedded calls or enabled fallbacks; even a single read-only call is prohibited. Past or present use for unrelated work, purchases, accounts, installed software or supported but unused options do not themselves remove eligibility. Independent tools and models, lawful commercial use and resulting income remain permitted when this project's use is independent and all other conditions are met. Section 11 requires eligibility and explicit written consent from each relevant grantor to restore terminated rights; switching tools does not automatically restore them. Other general duties remain governed by their respective provisions. Read the full license before use. Third-party licenses remain independent. This summary does not alter the rights and limits in the full license or provide access to external services.
<!-- synapse-restricted-license:end -->

Synapse 0.4.5 的本组件基于 Swarm 0.4.5，保留通用双语说明、论文写作与离线工单功能。AgentIkaros 对其有权许可的本项目自有部分正式采纳根许可；它是独立限制性源码许可，不等同于标准开源许可。第三方按各自原许可处理。见[第三方说明与许可边界](THIRD_PARTY.md)。

| 组件 | 本包的范围 |
|---|---|
| 工单 | work-packet/2 的角色、选项、范围、装配、等待及读回。选用协议或接口时同时带上两份互引文档 |
| 输入 | input-notice/1 的缺件分流和本地去重。不会打开工单引用的业务资料 |
| 流程 | workflow-view/1 保存 V9.1 的节点、端口、连接、循环与方法。38 个节点支持工单，12 个只作说明。无自动调度或研究执行 |
| 角色和指引 | 四类角色、六份新编通用指引。按工单明确选用，不从自然语言自动推断。无图谱选项 |
| 选型 | 单一模拟环境保留请求、授权快照、有效期、工具、预算和作者核对。没有真实供应商接口。渠道登记只决定审查要求 |
| 批检查与恢复 | 原有本地批校验和 SQLite 模拟回执。没有跨机器同步、身份认证或远程确认 |
| 未包括 | 原版图像、网页、看板、外部材料、基准数据、历史结果、项目安装与集成工具 |

源码只导入 Python 标准库和包内模块。不附带解释器、第三方依赖、字体、模型或真实项目样例。
