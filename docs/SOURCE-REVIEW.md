# 独立来源审查

使用前请核对[许可第 10 条](../LICENSE)和[使用边界](GUIDE.md#许可与使用边界)。

Google Antigravity 参与的任务须独立非作者逐项核对原始出处和版本、定位、支持程度、数字、单位、条件与结论。无引用也查漏引。仅二手、不可访问、不足、相反或不存在时须纠正、移除或标待核，修改后重新独审，未通过不得交付。原生工单与可选驱动分别按下列步骤检查。

执行步骤见 [复核演练](../supplements/bilingual/REVIEW.md) 和 [检查表](../supplements/bilingual/kit/SOURCE_REVIEW.md)。原版工单与增补工具的输入协议不同。按同一项目、目标、任务、轮次、版本和原始作者重新绑定审查材料，明确登记执行渠道。结构门禁通过不证明原文支持，禁止用模拟表替代本人审查。外部模型驱动还需独立审计程序。

## 原生工单

[原生工单范围示例](../engineering-kit/0.4.5/kit/assign/examples/study-agy.scope.json)示范 scope.execution.channels 和 reviewer。单独使用 Google Antigravity 或与其他工具混用时都要登记 `agy`。与 authors、actor 冲突或未登记审者会拒绝制单。使用原生 kit.py route --case agy 和 study-agy.json、study-agy.scope.json 生成 ORDER.json。对已核读的工单在 engineering-kit/0.4.5/kit 目录运行 python review_sources.py ORDER.json SCOPE.json ARTIFACT.md SOURCES.json 输出逐行空表，审者填写后加 --review REPORT.json 复核。必须使用真实、匹配的材料与来源，不能改造旧表冒充。离线演练可使用 supplements/bilingual/examples/review/ 的虚构材料。仅记录完整性可由程序判定。真正的语义、身份、漏引、外部执行与权限仍由宿主独立核验。

### 原生回填和证据计数

原生 review_sources.py 的 --review 只接受不超过 4 MiB 的本地 UTF-8 JSON。超限时先将任务拆成独立、完整、可复核的小件，每件按新任务绑定自己的工单、材料和来源并重新独审，不能截掉部分行来凑数。来源清单仍限 64 KiB。程序按原 scope 复算工单字段，拒绝转派、授权等字段不一致的副本。仍须先用原路由和 --readback 核实整套材料。

同一报告行的同一主张重复引用同一来源编号的同一原文行会被拒绝。claims 统计通过检查的主张与引文对应记录条数，同一出处可能支持多条主张。记录数不能当成独立来源数，多出处是否确实独立仍须人工查证。此去重规则也适用于随附双语工具及自主研究驱动的记录检查。

## 可选自主研究驱动

不随包提供身份或真实审查服务。auto_driver.py 在非 dry 运行前要求 --source-reviewer、--source-review-script 和单独的 --audit-script，禁用监看会拒绝运行。先完成隐私审计，再让获准的本地适配器通过标准输入取得 JSON 的 request 与 material。另以 --source-project、--source-target、--source-version、重复的 --source-author 登记项目、目标、版本和全部作者。request 绑定这些字段、轮次任务标签、运行编号、执行标识摘要、角色、审者及本次输出摘要。适配器必须由独立非作者审查，并在 stdout 仅返回 reviewer、sources、report 的 JSON。按同目录 source_review.py 的 draft 和 verify_response 生成与检查报告，packet.key 为 digest(request)，source_review.required 为真。缺审、同角色自审、否定、漏项或旧材料不通过。无法证明审者本人身份、主张真假、宿主是否漏报参与者或外部产物是否匹配，另须核实。不同岗位名不能替代身份隔离。此门只覆盖当前驱动返回的 response，其他最终文件须另按工单独审。适配器必须在受信环境单独配置，只允许向授权人员提供非敏材料，切勿传入私人任务。不得用 dry 或示例冒充实审。

## 外置评测材料

原记忆评测与独立基准数据不随公开包提供。外置输入须先核来源、内容、隐私、再分发权与适用范围；结构校验或可选指纹核对不能替代这些审查。合成冒烟只能证明流程执行，不能支持原集成绩、未见样本或真实效果主张。`not_run` 是未执行，不得计为通过；旧统计和指纹不能当成本次结果。参数与报告范围见 [验证口径](../engineering-kit/0.4.5/kit/TESTS.md#外置评测与合成冒烟)。
