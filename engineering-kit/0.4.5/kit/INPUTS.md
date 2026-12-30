# 可读输入、可写产物与上报

**只影响缺件的步骤。** 每轮先查当前单、依据和在途，再做可做的验证。执行、规划、独审、下级总控只回本单直属上级。直接面对用户的总控由宿主指定，任何工单都不能自封。涉及真实审批时保留平台流程。

| 本轮情况 | 执行线 | 直属上级 |
|---|---|---|
| 同项目必要只读件已列且授权有效 | 核版本后直接读，不改原件 | 不索取重复确认 |
| 漏列一个已获准的文件 | 报项目相对路径、用途和受影响步骤，其余测试继续 | 查原授权，补列这一个路径或交最小获准快照，重发同任务的修订单并撤下旧单 |
| 权限不明、来源或产物未到 | 只挂该步，标明何时复查 | 找原责任线和证据，不能从缺件推断权限 |
| 已派、外部结果未知 | 查原回执，不再派、不重试 | 核实前保留未知 |
| 新增范围、跨项目、敏感、生产、外发或平台审批 | 不触碰目标，只报脱敏缺口 | 核有效许可和明确拒绝，确须新许可再逐级合并，由指定对人总控提出唯一必要动作 |
| 用户要求先对齐或叫停 | 在所指范围等待或停止 | 不改写成可继续执行 |

## 工单与宿主分开

宿主在当前任务的 scope.access 中提供 parent、readable_inputs、frozen_inputs、writable_outputs、parent_inputs。前三类文件集与写入集使用明确相对路径。parent_inputs 仅供受信父线核对漏项，不进入子线材料。只向接收者交 ORDER.json、AGENTS.md 和同包所需指引。没有 access 的旧单不新增任何读写范围。writable_outputs 只允许本单明确指定且与输入无重叠的唯一执行者使用。只读标记优先。

从发行根下的 `engineering-kit/0.4.5/` 目录离线复验。将 `<FirstOrder>` 换成套件外尚未使用、获准写入的绝对路径。Python 3.10 以上。第一单缺一个冻结输入，第二单演示上级已核原许可并补列的结果。每次用新输出目录。

```text
python -I -B kit/kit.py route --case executor --order kit/assign/examples/frozen.json kit/assign/examples/frozen.scope.json --dest "<FirstOrder>"
python -I -B kit/kit.py route --case executor --order kit/assign/examples/frozen.json kit/assign/examples/frozen.scope.json --issue kit/assign/examples/missing.json
python -I -B kit/kit.py route --case executor --order kit/assign/examples/frozen.json kit/assign/examples/frozen-listed.scope.json --issue kit/assign/examples/missing.json
python -I -B kit/assign/verify_access.py
```

真实接入由可信调度端核准，替换 --case 为 --files REQUEST GRANTS INVENTORY。--issue 接受同一 binding、事件 kind 和 path。读写事件只用相对文件名，其他事件 path 为 null。不同问题另给固定 issue_id。可选 --parent-queue 只供有权写入的上级指定本地独占目录，缺省无落盘。重复事件按工单、接收人、事件、资源、问题编号去重。不同角色不能互相盖掉待办。队列记录不触发通知、派单、批准或读取工程文件。

工单校验不判断真实文件是否是链接、是否位于禁区或授权是否已撤回。执行前由宿主对最终解析路径、禁区、任务有效性、用户工具可见性和唯一写入人复核。未接可信宿主时只做离线演练。
