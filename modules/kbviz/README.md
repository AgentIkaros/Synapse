# 可选模块 kbviz：知识库图谱页：条目关系画成可离线打开的网页

## 干什么

把知识条目和它们之间的关系画成一张可离线双击打开的网页（knowledge/generated/index.html）。

## 什么时候需要

条目多了想看全局关系时装；平时用不着。

## 一句话装、卸

- 装：对智能体说“给本项目装 kbviz 模块”。它运行 `<python> ops/module.py install kbviz`，会先自动装上依赖的 kb。
- 卸：说“卸掉 kbviz 模块”。它运行 `<python> ops/module.py uninstall kbviz`。有别的模块依赖它时会拒绝，并列出是哪些。卸下的文件挪到 `modules/_removed/` 下，不删；项目数据（条目、记录、日志）不动。

## 接入步骤

不用填接入信息，装上就能用。

## 常见问题

- **旧项目里本来就有这些文件**：`ops/module.py list` 会显示“已装（旧项目，文件在）”。要换成模块方式管理，运行一次 install：文件按新版更新（旧的先改名 `.bak-旧项目`），AGENTS.md 里已有的规则不重复加。

图谱单页内嵌随附脚本和可展开的第三方许可。安装时保留 vendor 目录，含 CYTOSCAPE-LICENSE.txt 和 BUNDLE-NOTICES.txt。对外分享前请另核知识条目授权。
