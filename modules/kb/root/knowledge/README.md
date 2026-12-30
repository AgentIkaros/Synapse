# {{PROJECT_NAME}} 知识库

带出处的项目知识：事实、做法、事故、理由放 `entries/`，决定放 `decisions/`。下面的命令都用 `{{PYTHON}}` 跑，脚本在 `knowledge/tools/`。

## 查

```
kb.py query "<关键词或一句话>"      每条一行摘要，默认只列现行条目
kb.py show <id>                     全文、出处、关系、原话
kb.py status [<键>]                 配置、开关、版本的现行值
code_scan.py --query <符号或文件名>  代码位置（需 codeindex）
code_scan.py --map                  仓库地图（需 codeindex）
storage_scan.py --summary           空间占用摘要（需 data）
```

单装 `kb` 提供知识库命令。交接模板及技能里提到的 `ops/tasks.py`、`ops/inbox.py` 分别由 `tasks`、`inbox` 提供，总协调技能 `coordinator` 与派活检查由 `dispatch` 提供。`basic` 组含待办与收件箱，不含 `dispatch`、`codeindex`、`data` 或 `kbviz`。先用 `{{PYTHON}} ops/module.py status` 核对。未安装时按交接文件人工核对分工、期限与回执，缺少的扫描或可视化标为未运行。

## 写

```
kb.py decide ...                    记决定（见 SCHEMA.md）
kb.py agi-decide / agi-update ...   记智能体自主决策、追加执行结果
kb.py agi-query / agi-show <id>     按角色/模型/轮次/状态筛查 agi 决策
kb.py validate --only <id>          改完一条后校验这一条
kb.py build                         重建索引和现行决定一览
kb.py doctor                        全量校验、待办、逾期复核
```

条目和决定的格式见 `SCHEMA.md`。改完条目要 `build` 之后才能查到。

## 目录

| 目录 | 放什么 | 谁写 |
|---|---|---|
| `entries/` | 条目，一条一个文件 | 智能体，带出处 |
| `decisions/` | 决定记录、`CURRENT.md` 一览 | 只经 `kb.py decide` |
| `agi-decisions/` | 智能体自主决策（`agi-d-...`） | 只经 `kb.py agi-decide` / `agi-update` |
| `plans/<专题>/` | 方案、设计、诊断、研究。可以在 `project.json` 的 `paths.plans` 里指到别处 | 智能体 |
| `runbook/` | 操作手册 | 智能体 |
| `handover/<日期>/` | 交接，可以在 `project.json` 的 `paths.handover` 里指到别处；会话账单独存放在 `knowledge/handover/_sessions/` | 智能体及获准的会话记录工具 |
| `status/` | 配置现行值的快照 | 项目自己的回读脚本 |
| `eval/queries.json` | 检索测试题 | 智能体，见下 |
| `voice-glossary.json` | 项目易错词表与误改反例（按需自建，见 `SCHEMA.md`） | 智能体 |
| `views/`、`generated/` | 索引缓存与脚本生成物（原件为真值，可随时丢弃重跑 `kb.py build`） | 不手改 |

## 可选的宿主事件

项目默认不绑定宿主。先按项目根的 `HOST.md` 接入并核实权限，登记处理器不保证事件已经触发。

- 压缩事件 `session.compact` 只有在 `capture_authorized` 为真、提供会话标识和项目内获准的记录路径时，才会尝试留存会话账。记录可能包含用户原话，须另核授权和访问范围。
- 扫描单独授权。仅在 `scan_authorized` 为真且安装 `codeindex` 时，压缩事件才可启动 `auto_scan.py`。它按配置、间隔和资源预算扫描代码，安装 `data` 后才有空间盘点。CPU 过高时可能延后或跳过。先核对扫描和建库来源范围，再按需手动运行 `auto_scan.py --force`。此选项跳过间隔限制，默认会尝试重建知识索引。
- 宿主转发 `user.prompt` 且已启用注入时，按关键词、历史线索和命中程度判断是否带出条目。默认最多 3 条，启用会话内去重。规则和阈值见 `kb-config.json`。

## 检索测试题

`eval/queries.json` 是一个数组，每题 `{"q": "问题", "expect": ["应命中的 id"], "note": "说明"}`；`expect` 留空表示这题应该查不到。`kb.py eval` 报命中率，`kb.py eval --compare-expand` 对比开关外扩。改检索参数、或发现某次该查到却没查到时，把那个问题加进来再调。`kb.py stats` 里的高频问题和未命中问题是现成的出题来源。

## 图谱页（可选）

另装 `kbviz` 并确认索引与来源可用后，运行 `kb.py render`，生成 `generated/index.html`，双击打开。平时不生成，智能体不读它。
