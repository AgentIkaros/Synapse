# 可选模块 dispatch：派活护栏：任务书检查、总协调和派活 skill

## 干什么

派活前检查任务书是否与在途写入集重叠、删减任务是否缺少上限。随附 `coordinator` 和 `dispatch` 两项技能。

## 什么时候需要

有总协调给多条线派活的项目装。

## 一句话装、卸

- 装：对智能体说“给本项目装 dispatch 模块”。它运行 `<python> ops/module.py install dispatch`，会先自动装上依赖的 kb、inbox。
- 卸：说“卸掉 dispatch 模块”。它运行 `<python> ops/module.py uninstall dispatch`。有别的模块依赖它时会拒绝，并列出是哪些。卸下的文件挪到 `modules/_removed/` 下，不删；项目数据（条目、记录、日志）不动。

## 接入步骤

- 手动检查用 `<python> ops/dispatch_check.py check <任务书>`，只检查，不登记。未通过或有冲突时先核对在途工作，不要派出。
- 需要登记时用 `<python> ops/dispatch_check.py register --line <线名> <任务书>`，再用 `<python> ops/dispatch_check.py list` 核实。任务结束或撤回时运行 `<python> ops/dispatch_check.py close --line <线名>`。
- 默认安装会在 `.synapse/host.json` 登记处理器。只有宿主显式接入 `tool.before`、传入有效事件并执行检查决定时，才有派活前的自动检查。核实登记结果，不重复登记。
- `tasks`、`count` 和 `autocommit` 是独立模块，单装 `dispatch` 不含这些模块。`checks` 也须另装并登记检查项，`coordinator` 与 `research` 组均不含它。缺少模块时，按任务书人工核对期限、用约定方法实测并报告，未运行的检查标为未运行，不自动提交。
- 如遇同名文件或旧项目，先用 `<python> ops/module.py list` 查看状态。保留既有文件，按安装提示核对差异，未经授权不要覆盖。
