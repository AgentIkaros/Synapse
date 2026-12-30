# 独立来源审查清单 / Independent Source Review Checklist

<!-- synapse-restricted-license:start -->
**许可结构。** 这是一份连续编号第 1–11 条的独立限制性源码许可：第 1–9 条保持 Apache License 2.0 的原有顺序，未受影响的英文句段沿用原文，仅在必要处作最小衔接；第 10 条列明禁用主体和行为，第 11 条规定违禁后果与恢复。本许可不等同于 Apache License 2.0，不提供并列或备选授权；中文为同序的非官方全译。合格用户的使用、修改、商用、收费分发和支持等一般权利及原有义务保留；指定集团的现有和未来全部产品、服务、模型、工具及智能体运行框架（Agent Harness）均在禁用技术定义内，不限品牌；框架换独立模型、独立框架接禁用模型均不豁免，未采用受禁组件的独立兼容技术不因此受禁。再分发依第 4 条的通用义务及新增传递段、并结合第 10.8 条，转交完整英文许可、提示第 10 条并向下游传递限制及适用声明；第三方原许可不变。本许可不为普通合格用户本地合规使用增设账号、审批或资格检查；项目守卫与外部功能配置另按说明。

**License structure.** This is one continuous, independent restricted source license numbered 1–11. Sections 1–9 retain the order of Apache License 2.0; unaffected English passages are retained verbatim, with only necessary connecting changes. Section 10 specifies excluded entities and prohibited conduct; section 11 governs the consequences and restoration. This is not Apache License 2.0 and offers no parallel or alternative grant. The Chinese text is an unofficial full translation in the same order. Eligible users retain the general rights and duties, including use, modification, commercial use, paid redistribution and support. Excluded technology includes all the specified group's present and future products, services, models, tools and agent harnesses, regardless of branding. An independent model does not permit an excluded harness, nor an independent harness an excluded model; independently compatible technology without excluded components remains available. Section 4 retains the general redistribution duties and adds requirements to carry the complete English license, draw attention to section 10 and pass restrictions downstream, as cross-referenced by section 10.8. Third-party licenses remain unchanged. The license adds no account, approval or eligibility-check process for compliant local use; project guards and external-feature configuration still apply as documented.

**限制性源码许可**：Synapse Restricted Source License 1.0 / Synapse 限制性源码许可 1.0，标识 `LicenseRef-Synapse-Restricted-1.0`。英文完整条文见发行包根 `LICENSE`；中文同序对照见发行包中的 `docs/LICENSE.zh-CN.md`（随发行包提供；工单副本不替代英文整套原文）。这是连续第 1–11 条共同适用的独立限制性源码许可，不等同于标准 Apache License 2.0，不提供并列授权。

**使用限制**：第 10 条禁止第 1 条定义的指定公司及其关联企业，以及代表其或为其利益行事者使用、参考本项目或从中获益。其他合格用户按本次处理本项目的方式判断：不得借禁用技术读取、处理、驱动或监控本项目，不得向禁用方或禁用技术提供项目材料、相关数据、访问权限或操作，包括经第三方工具、额度、嵌入调用或已启用回退转送；只读一次也不例外。仅在无关项目使用、曾使用、购买、持有账户、安装软件或平台支持未使用选项，本身不使用户失去资格；本次采用独立工具/模型且无禁用技术路径时，可按完整许可使用及合规商用并取得收益。针对该集团及代表该集团或为其利益行事者的禁令及其他条款仍适用；真实违禁后的终止及恢复依第 11 条处理，须具备资格并取得相应各授权方的明确书面同意，切换工具不自动恢复；其他通用义务仍按相应条款适用。使用前应逐项核对许可全文，不得仅凭本摘要推断授权；本页不提供外部接入或调用指令。

**独立第三方许可**：第三方代码、资料及商标仍按其原有许可和权利范围处理，应保留各自版权、许可、免责与来源说明。根许可不改写第三方许可，单项第三方许可也不授权使用整个项目。

AgentIkaros 已对其有权许可的本项目自有部分，在 v0.4.5 正式采纳本许可。第三方及独立权利和原许可不变；本摘要不替代完整条文，也不另设授权或限制。

AgentIkaros has formally adopted this license for v0.4.5 for the project-owned portions that AgentIkaros is entitled to license. Copyright holder for those portions: AgentIkaros. Independent third-party rights and licenses remain unchanged. This is one independent restricted source license with continuous sections 1–11, not a parallel standard Apache License 2.0 grant. Section 10 excludes the company group defined in section 1, and anyone acting on their behalf or for their benefit, from using, studying or benefiting from this project. For other eligible users, the restriction concerns each use of this project, not unrelated work. The project must not be read, processed, operated or monitored through excluded technology, or provided to excluded recipients through third-party tools, credits, embedded calls or enabled fallbacks; even a single read-only call is prohibited. Past or present use for unrelated work, purchases, accounts, installed software or supported but unused options do not themselves remove eligibility. Independent tools and models, lawful commercial use and resulting income remain permitted when this project's use is independent and all other conditions are met. Section 11 requires eligibility and explicit written consent from each relevant grantor to restore terminated rights; switching tools does not automatically restore them. Other general duties remain governed by their respective provisions. Read the full license before use. Third-party licenses remain independent. This summary does not alter the rights and limits in the full license or provide access to external services.
<!-- synapse-restricted-license:end -->

## Google Antigravity 适配规则

只要任务的任一步由 Google Antigravity 执行，包括混合执行、转交和修订，就必须在 execution.channels 中保留 `agy`，预先指定非作者担任独立来源审查人（Independent Source Reviewer）。规则同样适用于代码、图表、摘要和没有列参考文献的结果。执行者和参与写作、改图、改数据或提供原稿的人均不得代签。无需安装或调用任何服务。

协调人从可信记录核实执行经过、完整作者名单、独立来源审查人身份和独立性，确认工单中的 reviewer 由另一人或独立审查线担任。不得通过删除执行记录、换别名或切换工具免审。无法确认则暂停验收。工单准备、批检查和材料读回均不等于通过验收。

## 逐条核查

1. 锁定本轮工单、交付版本和逐行审查稿。按正文、注释、图题、图轴、表格、代码与附件逐项列出可核实主张。非文本材料另作逐项转录并记原位置及原件标识。核对转录完整性，保留原件供复查。
2. 找到真实原件。核对责任主体、标题、原始发布入口、版本、日期和更正情况。打开实际内容，记录页码、节号、表号或行号以及必要上下文。链接可访问、搜索摘要、转引和模型回答都不能单独证明主张。
3. 核对原文是否直接支持结论。逐个核数值、符号、小数点、单位、分母、样本、条件、比较基线与例外。区分观测、推断和建议。用自己的话写明判断理由。仅在有权保留时存放最小摘录，不将原文上传给第三方。
4. 每行列出所有主张与来源的对应关系。同一主张涉及多条引文时分别记录。逐条记录支持程度、结论和审查人。无引用的行要说明为何无需引用，全文无引用也要独立检查是否漏掉事实、素材出处或借用的代码。
5. 原件不存在、只有二手转述、不可访问、支持不足、条件不符或结论相反时，记录原因并退回更正、移除或标为待核。待核不得计作通过。更改产物、来源或工单后重新生成审查表并由独立审查人复核，不能沿用旧结论。
6. 审查人完成逐项判断后填写报告。协调人核验报告来自指定独立来源审查人并对应最终版，再运行 gate。记录不完整或任一项仍有疑点，停止验收。结构通过后仍需核对身份、实物及语义，单独留存宿主验收决定。

## 程序能证明什么

gate 仅校验绑定、内容指纹、行覆盖、来源字段、摘录匹配、明示数字与单位、部分明显否定词冲突等可计算条件。它不访问链接，不认证签名，不能自动识别漏报的执行渠道、捏造的原件、断章取义或审查人说谎。review-record-complete 只说明审查记录齐备。任何结果均不授予发布权限。
