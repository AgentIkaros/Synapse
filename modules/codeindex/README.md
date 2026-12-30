# 可选模块 codeindex：代码索引：查符号、文件和依赖，压缩前后台更新

## 干什么

轻量代码索引：符号、文件、依赖，增量扫描；上下文压缩前在后台更新（低优先级、看 CPU 闸门）。

## 什么时候需要

有代码的项目装。

## 一句话装、卸

- 装：对智能体说“给本项目装 codeindex 模块”。它运行 `<python> ops/module.py install codeindex`。
- 卸：说“卸掉 codeindex 模块”。它运行 `<python> ops/module.py uninstall codeindex`。有别的模块依赖它时会拒绝，并列出是哪些。卸下的文件挪到 `modules/_removed/` 下，不删；项目数据（条目、记录、日志）不动。

## 接入步骤

不用填接入信息，装上就能用。

## 常见问题

- **旧项目里本来就有这些文件**：`ops/module.py list` 会显示“已装（旧项目，文件在）”。要换成模块方式管理，运行一次 install：文件按新版更新（旧的先改名 `.bak-旧项目`），AGENTS.md 里已有的规则不重复加。
