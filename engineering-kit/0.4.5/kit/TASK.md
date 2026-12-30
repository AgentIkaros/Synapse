## 来源核验

Google Antigravity 参与的任务须独立非作者逐项核对原始出处和版本、定位、支持程度、数字、单位、条件与结论。无引用也查漏引。仅二手、不可访问、不足、相反或不存在时须纠正、移除或标待核，修改后重新独审，未通过不得交付。详见模板中的 docs/SOURCE-REVIEW.md。

# 工程任务卡 · 空白，不代表授权或派出

【用户原话／附件】
仅在获准的本地任务中原样留存允许转交的内容。协作区或外部接收端改用脱敏任务摘要，移除本栏与未授权附件。

【独立附注｜事实、回执、交付路由】
线名：待填
任务号与版本：待填
开工：核对本项目入口、现行决定与最新回执。已核过同版资料只补缺口，遵守强制开工项。
目标：谁在何处用哪个交付物达成什么结果
范围：只读，未授权执行
直属上级：原派单人。执行、审核与下级总控只回这条线
可读输入：列同项目已核准的必要文件及版本。缺一件向直属上级报路径、用途、受影响步骤
冻结输入：逐件列出，只读。未交付的依赖单独登记，先做其余检查
写入集：只读
可写产物只在明确授权后替换上一行，填精确路径，另列唯一写入人。不得含输入
核对：上级补单或快照的依据、同任务在途、待核事项与复查条件
本轮节点、岗位、操作与限制：查 architecture/steps.md 和 bindings.json，按本步预计产物选 options。只读标记和岗位以受信任的工单为准，换步不得继承上一轮的卡。
不做：不改项目、配置、原件，不启动外部动作
产出：仅在本轮回报
完成标准：指定版本、目标端入口、可观察结果和证据位置
回报：发现、证据、未验原因。交接时附接手人、接单回执、下一次核对条件和截止

## 交接和续办

本项目总控与交接上级：____。只在本项目内核对任务和证据。首次把机主要求和推断分开。明确要求先对齐则只复述等确认。恢复取最新同任务检查点，沿用仍有效授权，先核在途。缺接口的先行稿填假设、版本、弃用成本与待核字段。

科研工单标注证据来源、风险、竞争解释、方法、判据与止损条件。监测到停滞、异常或矛盾，先分诊再补查原文、负结果和邻域方法。能区分解释的试验可并行。交回同口径证据、零结果、失败、偏离与未决项。

## 调研关系图（适用时）

中心与资料边界 ____　截至 ____　直接项展示 / 已核 ____　相关项 ____　待核及原因 ____
输入版本 ____　完整清单 ____　两态与坐标检查 ____　来源和限制 ____
按 atlas/README.md 使用关系星图 v1.0。只读检查不生成文件。

## Synapse v0.4.5 · 交接字段

按涉及的阶段填写。证据给脱敏引用，原文与推断分开。未用的研究项可省略。

- 绑定　project / target / task / round / version
- 首轮意图　goal / deliverable / boundary / acceptance / assumptions
- 恢复　role / owner / in_flight / evidence / pending
- 先行稿　assumptions / version / discard_cost / pending
- 研究记录　sources / risks / alternatives / methods / plan / monitor / checks / outcomes / deviations
- 运行中探索　signals / diagnosis / search / branches / baseline / metric / decision

工作状态分开记录，不能用接单、计划或归档推定完成。

- alignment　aligned / wait_alignment / wait_input / ready / provisional / reconcile / blocked / stopped
- study　planned / blocked / stopped / needs_evidence / archived / inconclusive
- handoff　provisional / missing_scope / writer_conflict / not_authorized / wait_inputs / repair / review_conflict / wait_review / missing_permission / stop / ready_to_verify / verified

出现停滞或矛盾时，填清触发证据、竞争解释、原始出处和最小判别试验。保留原基线与口径，写明换路依据或暂时未知的部分。

参见[架构索引](architecture/README.md)及[接口与岗位](architecture/interfaces.md)。
