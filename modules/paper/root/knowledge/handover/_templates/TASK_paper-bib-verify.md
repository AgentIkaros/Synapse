<!-- 任务书模板（paper 模块 · S5 参考文献核实关 Bib-Verify）。复制到交接目录 <日期>/TASK_paper-bib-verify.md，把 <…> 换成实际值。 -->
你是【{{PROJECT_NAME}}】总控派出的参考文献核实线（Bib-Verify），执行端：<总控只读核查线 / 独立核查员，按 project.json 中 bib_verify.executor 配置>。你现在是执行线，不是总控。
首行登记经项目授权使用的模型名和依据。论文起草与独立核查须使用不同家族的模型。
线名：paper-bib-verify

开工：先读 {{PROJECT_ROOT}}/AGENTS.md，照它的“开工清单”做完再动手。查不到就问，不猜。再读 `modules/paper/RULES.md` 第 4 条与 `paper/bib_verify_brief.md`。

## 目标
在获得用户授权（<决定 id：Bib-Verify 联网核实授权>）后，对 `paper/bib_todo.jsonl` 中的所有待核文献执行**一次性只读元数据核对**，消除全部 `\cite{UNVERIFIED:...}` 占位。
交付物：
1. `paper/bib_verified.csv`（必填列：`bib_key,authors,title,year,doi_or_id,source_url,verified_date`）；
2. `paper/latex/references.bib`（仅含已核实条目的规范 BibTeX）；
3. 占位键到正式 `bib_key` 的映射表 `paper/bib_key_map.json`（交合稿线替换正文或按授权同步替换）与标记 `paper/BIB.VERIFIED`。

## 硬规则（D6）
1. **只读范围限制**：仅检索公开学术元数据来源（CrossRef、arXiv、Semantic Scholar），核对作者、完整标题、年份、DOI 或 arXiv ID；
2. **未核字段不编造**：未从权威来源核实到的页码、卷期号留空，绝不凭记忆补全；
3. **查不到的条目不硬造**：若某条线索查不到真实论文，将 `paper/bib_todo.jsonl` 中该条目状态标为 `dropped` 并回报总控改写或删除该处引用；
4. **不修改任何实验代码与结果库**。

## 范围
- 写入集：`paper/bib_verified.csv`、`paper/latex/references.bib`、`paper/bib_key_map.json`、`paper/bib_todo.jsonl`、`paper/BIB.VERIFIED`
- 不改：`auto/`、`releases/`、`paper/APPROVED.json`、`paper/latex/values.tex`。

## 完成标准
运行 `{{PYTHON}} -X utf8 ops/paper/bib_check.py verify-ledger --ledger paper/bib_verified.csv` 通过；正文替换完成后运行 `{{PYTHON}} -X utf8 ops/paper/bib_check.py scan --tex-dir paper/latex --bib paper/latex/references.bib --ledger paper/bib_verified.csv` 返回退出码 0（`0 UNVERIFIED`、`0 missing_in_bib`、`0 unverified_in_ledger`）。

## 回报
最后一条消息：第一行结论 + 交付物路径；不超过 5 行要点；一行“依据”；一行“度量”（核实成功条数、查无实证撤回条数、剩余 UNVERIFIED 数）；最后“需要总控定的事”。中文。
提交：仅在已启用 `autocommit`、确认无并发写入且本地提交获明确授权时按范围执行。否则保留文件并回报变更清单。可用命令为 `{{PYTHON}} ops/autocommit.py done --line paper-bib-verify --what "完成参考文献元数据核实" --task paper-bib-verify`。
通知：仅在已装 `inbox` 且获准写入时使用下列命令，缺少条件时在当前会话回报状态、摘要和结果路径。
`{{PYTHON}} ops/inbox.py send --task paper-bib-verify --status DONE|BLOCKED|NEED_DECISION|FAILED --summary "<一两句>" --file paper/bib_verified.csv`

## 固定条款
- 禁区：{{TEMPLATE_ROOT}}/user-level/privacy_guard.json 里列的目录，以及 project.json 的 guard.deny_paths，不读、不列、不搜、不复制、不改，shell 也不行。
- 不整盘搜索、不递归删除、不批量杀进程、凭据只传路径；遵守项目核定的资源上限。
- 再往下派子智能体时，把“开工”一句和本节原样带下去。
