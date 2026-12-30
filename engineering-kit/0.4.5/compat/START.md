## 来源核验

Google Antigravity 参与的任务须独立非作者逐项核对原始出处和版本、定位、支持程度、数字、单位、条件与结论。无引用也查漏引。仅二手、不可访问、不足、相反或不存在时须纠正、移除或标待核，修改后重新独审，未通过不得交付。详见模板中的 docs/SOURCE-REVIEW.md。

# Synapse v0.4.5 工程模板

项目入口使用现有 AGENTS.md 和各模块规则。执行、规划、独审和下级总控只回直属上级。已列且有效的只读件直接核对。严格只读任务走原回执，不调用会写入的工具。

- 拟单按 TASK.md（生成项目的 `TASK.md`） 分列直属上级、可读输入、冻结输入、写入集。合成演示和上级处理缺件见 INPUTS.md（生成项目的 `INPUTS.md`）。
- 由可信派单端核对实际任务和宿主。项目的 `python -I -B ops/work_order.py --files REQUEST GRANTS INVENTORY --order STEP SCOPE --dest NEW` 只准备一轮工单。父线分诊时把 --dest NEW 换成 --issue EVENT。模板路径失效时只报上级，不能换成任意脚本。
- 有文本派工模块时，另用 `python -I ops/dispatch_check.py check ORDER.txt` 核对在途写入冲突。每行一个字段，路径用顿号分隔，无输入或无写入填“无”。路径含空格或标点使用结构化工单。执行前由宿主核实际路径、禁区和授权。
- 本地收件箱只给项目直属总控 coordinator。其他上级走原派单通道。旧 NEED_DECISION 转成给总控的 BLOCKED。缺件写明用途和受影响步骤，通知键使用任务、轮次、版本、线和问题的稳定组合。真正需要新授权时只由指定对人总控通过既有审批流程办理。
- 打开 项目板（生成项目的 `BOARD.html`） 查看本项目快照。初始为空，离线导入，不连接真实对话。按 流程节点（生成项目的 `architecture/steps.md`） 取指引，调研可视化看 关系星图（生成项目的 `atlas/README.md`）。

本机模板负责准备工单。项目板、图和工单不能替代授权、实际接手或独立验收。
