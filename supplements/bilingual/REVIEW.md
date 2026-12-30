# 来源审查 / Source Review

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

[执行渠道](kit/channels.json) 用于说明任务实际经过的工具，和路由示例中的模拟环境分开记录。所有工单必须提供 execution。纯本地演练可使用 channels 为仅含 local 的数组，reviewer 可为空。只要任一部分经过 **Google Antigravity**，就必须加入 `agy`，包括混用其他工具的情况。列全 scope.authors，并指定不在作者列表中且不同于执行者的 reviewer。四类岗位均适用。保留该记录直至验收。

## 先看一次虚构演练

先按[准备演练目录](README.md#准备演练目录)在正式套件和现有项目之外解压完整发行包，保留权利文件。切换到演练副本的 `supplements/bilingual/`，确认 `evidence-order` 尚不存在。下列命令和文末测试都在这里运行。数据使用虚构称量记录，独立来源审查人（Independent Source Reviewer）checker 与作者 writer、执行人（Task Assignee）worker 不同。示例不启动工具或请求链接。

```text
python -I -B -X utf8 kit/kit.py prepare examples/host.json examples/review/job.json examples/review/scope.json evidence-order
python -I -B -X utf8 kit/kit.py review-plan examples/host.json examples/review/job.json examples/review/scope.json evidence-order examples/review/result.md examples/review/sources.json
python -I -B -X utf8 kit/kit.py gate examples/host.json examples/review/job.json examples/review/scope.json evidence-order examples/review/result.md examples/review/sources.json examples/review/confirmed.json
```

第一步在工单中标记 pending，随单附上[独立审查清单](kit/SOURCE_REVIEW.md)。第二步在终端输出本版空表，供指定审查人逐项填写。第三步读回原工单并核查演练报告。将最后一个文件名换成 `false-quote.json`，摘录把 12 写成 21，程序应拒绝并返回退出码 2。

## 用自己的记录复核

制单前先按文件字节数估算。交付稿、来源目录、工单输入和其他普通输入各限 64 KiB。只有 `gate` 的最后一个参数，即指定审查人填完的单份 UTF-8 JSON 报告，可达 4 MiB（4,194,304 字节）。逐行记录会使报告比原稿大，能生成空表并不保证填好后仍在限额内。

超限时将原任务拆成可分别核验的完整任务。每件重新制单，分别绑定交付稿、来源和审查人，重新生成空表、独审和核验。汇总时检查每一件的覆盖范围，不能删除原文行、截短报告或沿用旧签核。

| 记录 | 填写方式 |
|---|---|
| [工单](examples/review/job.json) 与 [范围](examples/review/scope.json) | scope.binding 完整复述 job。换人、换轮次或增加执行渠道时须重新制单 |
| [交付稿](examples/review/result.md) | UTF-8，每个非空行至少一条主张，或说明无需引文的理由。稿件最多 64 KiB（65,536 字节）。非文本实物仍须独立比对原件 |
| [来源目录](examples/review/sources.json) | 每份原件填写唯一 id、题名 title、出处 origin、版本 version、类型 kind、可访问性 accessible 与获准保留的最小原文行 lines。无引用用空数组 |
| [审查记录](examples/review/confirmed.json) | 由同一名指定独立来源审查人负责本表每行的判断。不得把示例确认值移用于别的任务 |

每条 claim 使用稿中原句。source 对应目录 id，locator 填原件页、节、表或行，line 从 1 起定位摘录数组，quote 与该行一致。values 按出现顺序列数字和单位，无量纲用 dimensionless。conditions 写共同条件，确实不适用才用 not-applicable。rationale 写复核理由。原文直接支持才可填 support 为 direct、verdict 为 supported。间接、矛盾、缺失或不可访问时使用 pending 并注明原因，退回修订。

表中每一行均由 reviewer 负责。无引文行也要填写 no_citation_reason 并排查漏引。确认独立性、已检查遗漏且全部有据后，才将 independent 和 omissions_checked 设为 true，decision 填 confirmed。修改工单、正文或来源后旧指纹失效，重新生成并独审。

## 结果怎么用

`review-record-complete` 只代表记录满足结构要求。独立来源审查人身份、执行渠道真实性、原始来源真实性、文字含义以及转录是否遗漏仍须由独立审查者和协调人核实。程序不作语义背书或发布决定。程序会拦截部分明显的否定词冲突。例如，主张“是 7 kg”而原文写“不是 7 kg”时会要求复核。它可能漏掉委婉否定或错误比较对象，也可能误报双重否定。数字筛查按文字匹配，可能拒绝换算、复杂公式、年份或编号，遇到这种情况保留原始依据并单独复核，不要删掉证据来通过检查。

用 `python -I -B -X utf8 tests/test_evidence.py` 运行正反例。
