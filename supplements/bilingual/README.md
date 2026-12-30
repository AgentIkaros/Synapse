# Synapse 0.4.5 · 离线工单工具 / Offline Work Order Toolkit

<!-- synapse-restricted-license:start -->
**许可结构。** 这是一份连续编号第 1–11 条的独立限制性源码许可：第 1–9 条保持 Apache License 2.0 的原有顺序，未受影响的英文句段沿用原文，仅在必要处作最小衔接；第 10 条列明禁用主体和行为，第 11 条规定违禁后果与恢复。本许可不等同于 Apache License 2.0，不提供并列或备选授权；中文为同序的非官方全译。合格用户的使用、修改、商用、收费分发和支持等一般权利及原有义务保留；指定集团的现有和未来全部产品、服务、模型、工具及智能体运行框架（Agent Harness）均在禁用技术定义内，不限品牌；框架换独立模型、独立框架接禁用模型均不豁免，未采用受禁组件的独立兼容技术不因此受禁。再分发依第 4 条的通用义务及新增传递段、并结合第 10.8 条，转交完整英文许可、提示第 10 条并向下游传递限制及适用声明；第三方原许可不变。本许可不为普通合格用户本地合规使用增设账号、审批或资格检查；项目守卫与外部功能配置另按说明。

**License structure.** This is one continuous, independent restricted source license numbered 1–11. Sections 1–9 retain the order of Apache License 2.0; unaffected English passages are retained verbatim, with only necessary connecting changes. Section 10 specifies excluded entities and prohibited conduct; section 11 governs the consequences and restoration. This is not Apache License 2.0 and offers no parallel or alternative grant. The Chinese text is an unofficial full translation in the same order. Eligible users retain the general rights and duties, including use, modification, commercial use, paid redistribution and support. Excluded technology includes all the specified group's present and future products, services, models, tools and agent harnesses, regardless of branding. An independent model does not permit an excluded harness, nor an independent harness an excluded model; independently compatible technology without excluded components remains available. Section 4 retains the general redistribution duties and adds requirements to carry the complete English license, draw attention to section 10 and pass restrictions downstream, as cross-referenced by section 10.8. Third-party licenses remain unchanged. The license adds no account, approval or eligibility-check process for compliant local use; project guards and external-feature configuration still apply as documented.

**限制性源码许可**：Synapse Restricted Source License 1.0 / Synapse 限制性源码许可 1.0，标识 `LicenseRef-Synapse-Restricted-1.0`。英文完整条文见 [LICENSE](../../LICENSE)；中文同序对照见 [LICENSE.zh-CN.md](../../docs/LICENSE.zh-CN.md)。这是连续第 1–11 条共同适用的独立限制性源码许可，不等同于标准 Apache License 2.0，不提供并列授权。

**使用限制**：第 10 条禁止第 1 条定义的指定公司及其关联企业，以及代表其或为其利益行事者使用、参考本项目或从中获益。其他合格用户按本次处理本项目的方式判断：不得借禁用技术读取、处理、驱动或监控本项目，不得向禁用方或禁用技术提供项目材料、相关数据、访问权限或操作，包括经第三方工具、额度、嵌入调用或已启用回退转送；只读一次也不例外。仅在无关项目使用、曾使用、购买、持有账户、安装软件或平台支持未使用选项，本身不使用户失去资格；本次采用独立工具/模型且无禁用技术路径时，可按完整许可使用及合规商用并取得收益。针对该集团及代表该集团或为其利益行事者的禁令及其他条款仍适用；真实违禁后的终止及恢复依第 11 条处理，须具备资格并取得相应各授权方的明确书面同意，切换工具不自动恢复；其他通用义务仍按相应条款适用。使用前应逐项核对许可全文，不得仅凭本摘要推断授权；本页不提供外部接入或调用指令。

**独立第三方许可**：第三方代码、资料及商标仍按其原有许可和权利范围处理，应保留各自版权、许可、免责与来源说明。根许可不改写第三方许可，单项第三方许可也不授权使用整个项目。

AgentIkaros 已对其有权许可的本项目自有部分，在 v0.4.5 正式采纳本许可。第三方及独立权利和原许可不变；本摘要不替代完整条文，也不另设授权或限制。

AgentIkaros has formally adopted this license for v0.4.5 for the project-owned portions that AgentIkaros is entitled to license. Copyright holder for those portions: AgentIkaros. Independent third-party rights and licenses remain unchanged. This is one independent restricted source license with continuous sections 1–11, not a parallel standard Apache License 2.0 grant. Section 10 excludes the company group defined in section 1, and anyone acting on their behalf or for their benefit, from using, studying or benefiting from this project. For other eligible users, the restriction concerns each use of this project, not unrelated work. The project must not be read, processed, operated or monitored through excluded technology, or provided to excluded recipients through third-party tools, credits, embedded calls or enabled fallbacks; even a single read-only call is prohibited. Past or present use for unrelated work, purchases, accounts, installed software or supported but unused options do not themselves remove eligibility. Independent tools and models, lawful commercial use and resulting income remain permitted when this project's use is independent and all other conditions are met. Section 11 requires eligibility and explicit written consent from each relevant grantor to restore terminated rights; switching tools does not automatically restore them. Other general duties remain governed by their respective provisions. Read the full license before use. Third-party licenses remain independent. This summary does not alter the rights and limits in the full license or provide access to external services.
<!-- synapse-restricted-license:end -->

**[中英名称对照 / Bilingual Glossary](NAMES.md)**　十个岗位、四类工单、七个命令、技能和常用术语。

Synapse（突触）是系列名。Swarm 指多智能体协作。工单标题显示工单类型，正文列出岗位、角色和本轮动作。

多人协作时，先检查谁能写哪份文件，再给每个人一份只含本轮指引的工单。缺少输入时，协调人能看出应该补哪一件。任务中断后，可以用本地回执判断哪些结果仍要核对。

本组件提供可移植的通用双语、写作与离线工单工具；其有权许可的本项目自有部分按已正式采纳的根许可使用，第三方权利保持独立。仅需 Python 3.10 以上的标准库，含 sqlite3。无需账户、模型、网络或安装程序。

## 准备演练目录

正式套件只读。先获得写入授权，在套件和现有项目之外选一个全新的临时目录。将完整发行 ZIP 另行解压到这里，保留原有目录结构、英文许可、中文对照及第三方声明。不要复制工作中的项目、仓库历史或本机配置。只在这份可写的临时副本里演练。

在副本中找到含 `README.md`、`tools/` 和 `supplements/` 的发行根目录，打开 PowerShell，执行以下命令一次。本文及[来源审查练习](REVIEW.md)的命令都从这个子目录运行。

```powershell
Set-Location -LiteralPath './supplements/bilingual'
```

确认当前目录包含 `kit/kit.py`、`examples/` 和 `tests/`。准备工单会创建新目录，测试和恢复演练也会写临时文件。遇到同名目录时换用新的练习位置，不要清空旧目录。

## 试做一张果园目录校对单

以下命令只使用虚构数据。程序不会读取示例里的 CSV，也不会真的生成校对报告。

```text
python -I -B -X utf8 kit/kit.py lint examples/batch.json
python -I -B -X utf8 kit/kit.py prepare examples/host.json examples/job.json examples/scope.json round-one
python -I -B -X utf8 kit/kit.py readback examples/host.json examples/job.json examples/scope.json round-one
python -I -B -X utf8 kit/kit.py issue examples/host.json examples/job.json examples/scope.json examples/issue.json
```

1. 批检查返回 `schema_valid: true`。试着给同一份报告安排第二名写入者，检查器会报 `overlap`。
2. 打开新建的 `round-one/AGENTS.md` 和 `round-one/ORDER.json`。P5 集成工程师（Integration Engineer）在本单担任执行人（Task Assignee）。worker 只能按清单读取目录，拟写的报告是 `out/report.md`。再次准备时请改用一个尚不存在的目录。
3. 读回结果应含 `local-readback`。它核对工单 JSON 的内容、文件集合与材料字节。接手、执行和授权状态仍为假。
4. 标签表只在上级的清单中。事件返回 `parent_add_one_or_snapshot`，提示 lead 核实后补列该文件或提供最小快照。其他工作可以继续。默认不写队列。

## 独立审查与依据

经 **Google Antigravity** 执行的任务必须预先指定非作者担任独立来源审查人（Independent Source Reviewer）。即使无引用也须核查是否漏引。[复核示例与验收命令](REVIEW.md) 和 [逐项清单](kit/SOURCE_REVIEW.md) 说明如何核对原始出处。程序只检查记录，不能代替原文审查。

参见 [研究方法与原始来源](REFERENCES.md) 和 [第三方说明与许可边界](THIRD_PARTY.md)。

## 换成自己的演练

[配置与边界](GUIDE.md) 说明如何选择角色、设置权限范围和解释回执。[流程定义](kit/architecture/workflow.json) 含 50 个节点、73 条连接。[接口表](kit/architecture/interfaces.md) 和 [协作协议](kit/architecture/PROTOCOL.md) 说明节点间传什么。它们描述协作分工，程序只负责准备材料和检查记录。

```text
python -I -B -X utf8 kit/kit.py nodes
python -I -B -X utf8 tests/test_packets.py
python -I -B -X utf8 kit/handoff/demo.py
```

最后一条命令在演练副本的脚本旁临时创建一个 SQLite 文件，模拟中断和恢复，完成后移除该临时文件。观察 `ACK_VERIFIED` 和 `RECONCILE_ONLY` 的区别。前者表示本地模拟单据的正文、标识、动作号、绑定与写入证据相符，后者需要查原记录。单据不一致时停止核对，不自动重试。本地一致性不能证明真实身份或外部操作成功。

## 版本范围

沿用 0.4.5 的工单装配、输入分流、批检查及本地回执逻辑。保留 V9.1 流程的节点和连接，独立入口使用通用离线配置和新编指引。没有旧项目安装器、服务、联网适配、发布命令或自动执行器。详见 [组件范围和许可状态](SCOPE.md)。

工单读回逐字节核对本版所需材料。既有任务请保留生成工单的原包，并按原版本、原授权核验；不要混用不同范围的材料。请分开解压，勿覆盖旧目录。
