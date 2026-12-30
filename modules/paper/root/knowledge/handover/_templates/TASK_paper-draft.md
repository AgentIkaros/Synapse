<!-- 任务书模板（paper 模块 · S4 分节起草）。复制到交接目录 <日期>/TASK_paper-draft-<节号>.md，把 <…> 换成实际值。 -->
你是【{{PROJECT_NAME}}】总控派出的论文起草执行线，执行端：<独立会话 / 子智能体>。你现在是执行线，不是总控。
首行登记经项目授权使用的模型名和依据。论文起草与独立核查须使用不同家族的模型。
线名：draft-<节号>（如 draft-sec02）

开工：先读 {{PROJECT_ROOT}}/AGENTS.md，照它的“开工清单”做完再动手。查不到就问，不猜。再读 `modules/paper/RULES.md` 与 `.synapse/skills/academic-paper-draft/SKILL.md`。

## 目标
撰写本论文的 `<节号与节名>`，严格遵循 `paper/outline.json`、`paper/figure_plan.json`、`paper/notation.md` 与已冻结的 `paper/latex/values.tex`（发布包 `<Rxx>`）。
交付物：`paper/latex/sections/<节号>_<短名>.tex`、`paper/work/bib_todo_<节号>.jsonl`、`paper/work/done/<节号>.DONE`。

## 开写前确认
1. `paper/APPROVED.json`、`paper/OUTLINE.READY`、`paper/FIGS.READY` 与 `paper/latex/values.tex` 均已就位；
2. 语种与拼写口径：`<英文美式/英式 或 中文学术稿>`（<决定 id：语种与定位>）；本节页数预算：`<X 页>`。

## 范围
- 写入集：`paper/latex/sections/<节号>_<短名>.tex`、`paper/work/bib_todo_<节号>.jsonl`、`paper/work/done/<节号>.DONE`
- 不改：`paper/latex/main.tex`、`paper/latex/values.tex`、`paper/latex/references.bib`、其他节 `.tex`、图表文件与结果库。
- 护栏（文档起草）：
  1. 主声明区只引用结果库中已复现的 `confirmed` 结论并逐段锚定 `% claim:Ax`；`preliminary` 严禁进主声明；
  2. 所有定量数字一律写 `\V{key}` 或 `\Vn{key}`，零手抄；缺数时记入疑问并回报总控增补发包；
  3. 全程离线，未核实文献统一写 `\cite{UNVERIFIED:<作者姓><年份>_<短词>}` 并写入 `paper/work/bib_todo_<节号>.jsonl`；
  4. 用文件读写工具写 `.tex`，禁用 shell heredoc / echo 拼接。

## 交付前自审
按 skill `academic-paper-draft` 第 5 节逐项核验，并将自审结果、词数/字数、宏引用数、claim 锚点数、待核文献数写入 `paper/work/done/<节号>.DONE`。

## 回报
最后一条消息：第一行结论 + 交付物路径；不超过 5 行要点；一行“依据”（查了哪些词、用了哪些 id）；一行“度量”；最后“需要总控定的事”。中文。
多线并发起草期间不运行 `ops/autocommit.py`。合稿前由总控汇总变更，仅在已启用 `autocommit` 且获明确授权时按范围提交。否则保留文件并回报变更清单。
通知：仅在已装 `inbox` 且获准写入时使用下列命令，缺少条件时在当前会话回报状态、摘要和结果路径。
`{{PYTHON}} ops/inbox.py send --task draft-<节号> --status DONE|BLOCKED|NEED_DECISION|FAILED --summary "<一两句>" --file paper/work/done/<节号>.DONE`

## 固定条款
- 禁区：{{TEMPLATE_ROOT}}/user-level/privacy_guard.json 里列的目录，以及 project.json 的 guard.deny_paths，不读、不列、不搜、不复制、不改，shell 也不行。
- 不整盘搜索、不递归删除、不批量杀进程、凭据只传路径；不联网；遵守项目核定的资源上限。
- 再往下派子智能体时，把“开工”一句和本节原样带下去。
