# 按本轮工作取用技能

0.4.5　·　[节点与操作表](steps.md)　·　[协作图](01-work.png)　·　[科研图](02-study.png)　·　[规则源](bindings.json)

**一个框描述一个步骤。一条对话可以接多个步骤，每次单独准备材料。** 常驻助手把意图交项目总控。总控确认当前项目、对象、任务、轮次、版本、执行人、岗位、节点和本轮产物。流程图上人工、核权、发布和状态旁路不自动派给执行线。

## 先试一条线，两轮工作

在发行根下的 `engineering-kit/0.4.5/` 目录执行。将 `<RoundOne>` 与 `<RoundTwo>` 换成套件外两个获准写入的新目录绝对路径。第三条命令复用第二条的实际路径。示例只准备本地合成材料，不会创建真实对话。目录名必须尚未使用。

```powershell
python -I -B -X utf8 kit/kit.py route --case executor --order kit/assign/examples/writing.json kit/assign/examples/writing.scope.json --dest "<RoundOne>"
python -I -B -X utf8 kit/kit.py route --case executor --order kit/assign/examples/basic.json kit/assign/examples/basic.scope.json --dest "<RoundTwo>"
python -I -B -X utf8 kit/kit.py route --case executor --order kit/assign/examples/basic.json kit/assign/examples/basic.scope.json --dest "<RoundTwo>" --readback
```

第一轮 E23 要求起草论文并交接，AGENTS.md 内只纳入这两项正文。第二轮 E26 做常规边界测试，目录仅含 AGENTS.md 和 ORDER.json。项目总控将新一轮的指引与本轮获准材料一起交给同一执行人，不附旧卡。脚本无法清除宿主已有聊天上下文。

**通用项目与单步包用途不同。** `init` 生成本项目的角色目录、图和看板。项目内手动选择时沿用 INDEX。带 `--order` 的 `route` 生成一次性最小工单。选卡在派工准备时完成，接单方不用再读完整目录。文件读回失败或状态为 waiting，不能把这一步当作有人接手。由上级继续跟进其他获准步骤。

## 数据来源与限制

- [工作单](examples/writing.json) 用 node 和 post 指定步骤、岗位，options 按已明确的本轮产物选用。只允许当前节点登记的操作。组合可去重；按本轮具体交付物分别派单。必要操作来自 bindings.json，不可从输入中删除。图、操作表、工单都用这个文件，节点与岗位对照原 V9.1 工作流。
- [宿主上下文示例](examples/writing.scope.json) 的 binding 须逐字段与工作单一致。state=ready、read_only、authors 和 available 均来自可信宿主。宿主必须另核最新任务、权限、别名、撤回和在途写入。样例不能充当许可，不得由执行人自行批准或用旧记录补空。
- 需要按已有外部记录做本地预检时，以 `--files REQUEST GRANTS INVENTORY` 替代 `--case executor`，格式见 [宿主选型说明](../routing/README.md)。宿主角色与岗位、作者独立性、能力及已核授权仍须全部匹配。缺能力只回缺项，换宿主需总控先核准相同任务的新目标。禁止补成全技能、提权或自动发出。
- `prepared` 表示离线材料齐备。receipt.key 绑定订单条件，不能验证材料来源，也不代表人已接手。读回入口另对照文件集合和逐字节内容。已过期或被撤回的宿主授权必须由原系统拒绝。旧工单和当时的 scope 可以在隔离目录重放演练，没有在线最新轮次账本。
- 各角色可按 [示例](examples/) 选择。lead 对应 coordinator，planning 对应 planner，review 对应 reviewer，study、notes 对应 executor。study-flash 和 study-agy 分别用 flash 和 agy。引用的工具只是本轮所需的可用材料，不自动调工具或打开真实知识库。申请披露、权限判断与发布始终沿用原系统。

## 回归

在发行根下的 `engineering-kit/0.4.5/` 运行 `python -I -B -X utf8 kit/assign/check.py`，核对图标签、岗位、选项组合、错绑、缺能力、只读、自审、交付物改动和看板生成。再单独运行 `python -I -B -X utf8 kit/assign/verify_access.py`，检查输入边界、上报去重和拒绝路径。

`python -I -B -X utf8 kit/kit.py test` 只汇总[公开检查子集](../TESTS.md)（`scope=public_checks_only`），不包含这两项专项检查，也不运行[浏览器图像回归](../qa/VISUAL.md)。真实外置评测未运行时单列 `not_run`。

## 接手与缺件

按[工单输入与上报](../INPUTS.md)核直属上级、版本、读写范围及在途状态。旧单缺字段不扩权。
