# 可选模块 checks：统一测试：一条命令跑项目登记的检查并计数

## 干什么

统一测试入口：项目登记的检查一条命令跑完，给出通过、失败的计数，回报照它写。

## 什么时候需要

有代码、有测试的项目装。

## 一句话装、卸

- 装：对智能体说“给本项目装 checks 模块”。它运行 `<python> ops/module.py install checks`。
- 卸：说“卸掉 checks 模块”。它运行 `<python> ops/module.py uninstall checks`。有别的模块依赖它时会拒绝，并列出是哪些。卸下的文件挪到 `modules/_removed/` 下，不删；项目数据（条目、记录、日志）不动。

## 接入步骤

先核对项目中允许执行的命令。按 `ops/checks.py` 文件开头的示例，在 `project.json` 的 `checks` 数组中登记唯一的名称和非空命令。命令会交给系统 shell 执行。只运行已核准的配置。

- 用 `<python> ops/checks.py list` 查看已登记的检查。列表为空时只提示如何登记。
- 用 `<python> ops/checks.py run [名字 ...] [--json]` 执行。省略名称会跑所有检查。任一名称未知、登记表为空、配置无效或无法读取时，整批不执行，退出码为 2，上次的 `ops/checks/last.json` 不更新。此时 JSON 输出为含 `ok=false`、`error` 和空 `results` 的对象。
- 实际执行后，JSON 输出为各项结果数组。全部通过返回 0，有失败返回 1。默认按退出码判定。若配置了 `count`，必须匹配到正的总数。配置了 `fail` 时，匹配到失败数也会判失败。

## 常见问题

- **旧项目里本来就有这些文件**：`ops/module.py list` 会显示“已装（旧项目，文件在）”。要换成模块方式管理，运行一次 install：文件按新版更新（旧的先改名 `.bak-旧项目`），AGENTS.md 里已有的规则不重复加。
