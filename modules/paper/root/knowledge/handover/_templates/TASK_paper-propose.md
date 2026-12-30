<!-- 任务书模板（paper 模块 · S2/S3 立项大纲与图表蓝图）。复制到交接目录 <日期>/TASK_paper-propose.md，把 <…> 换成实际值。 -->
你是【{{PROJECT_NAME}}】总控派出的论文构思与架构线，执行端：<独立会话 / 子智能体>。你现在是执行线，不是总控。
首行登记经项目授权使用的模型名和依据。论文起草与独立核查须使用不同家族的模型。
线名：paper-outline

开工：先读 {{PROJECT_ROOT}}/AGENTS.md，照它的“开工清单”做完再动手。查不到就问，不猜。再读 `modules/paper/RULES.md` 与 `paper/APPROVED.json`。

## 目标
基于已批准的 `paper/PROPOSAL.md`、`paper/APPROVED.json` 与结果库 `auto/results.sqlite`，完成论文结构蓝图与图表数源规划：
- 交付物 1：`paper/outline.json`（研究问题 RQ、主贡献清单及绑定的 `confirmed` `claim_ids`、各节角色与页数预算）；
- 交付物 2：`paper/figure_plan.json`（每张图/表绑定 `fig_id`、`kind`、`claim_ids`、`data_source`、`output_path`）；
- 交付物 3：`paper/notation.md`（全文统一符号表）与放行标记 `paper/OUTLINE.READY`。

## 范围
- 写入集：`paper/outline.json`、`paper/figure_plan.json`、`paper/notation.md`、`paper/OUTLINE.READY`
- 不改：`auto/results.sqlite`、`paper/APPROVED.json`、`releases/`、`paper/latex/` 正文。
- 护栏：主贡献与摘要只绑定 `APPROVED.json` 中已批准的 `confirmed` 结论；每张图/表必须写明 `release_keys` 或 `sqlite_query`，严禁手填无源图表；全程离线不联网。

## 完成标准
1. 运行 `{{PYTHON}} -X utf8 ops/paper/paper_gate.py validate-outline --outline paper/outline.json --figure-plan paper/figure_plan.json --db auto/results.sqlite --approved paper/APPROVED.json` 返回退出码 0（`passed: true`）；
2. 节页预算总和不超过 `APPROVED.json` 中的 `page_budget`。

## 回报
最后一条消息：第一行结论 + 交付物路径；不超过 5 行要点；一行“依据”（查了哪些词、用了哪些 id）；一行“度量”（RQ 数、贡献点数、图表数、总页数预算）；最后“需要总控定的事”。中文。
提交：仅在已启用 `autocommit`、确认无并发写入且本地提交获明确授权时按范围执行。否则保留文件并回报变更清单。可用命令为 `{{PYTHON}} ops/autocommit.py done --line paper-outline --what "完成论文大纲与图表规划" --task paper-outline`。
通知：仅在已装 `inbox` 且获准写入时使用下列命令，缺少条件时在当前会话回报状态、摘要和结果路径。
`{{PYTHON}} ops/inbox.py send --task paper-outline --status DONE|BLOCKED|NEED_DECISION|FAILED --summary "<一两句>" --file paper/outline.json`

## 固定条款
- 禁区：{{TEMPLATE_ROOT}}/user-level/privacy_guard.json 里列的目录，以及 project.json 的 guard.deny_paths，不读、不列、不搜、不复制、不改，shell 也不行。
- 不整盘搜索、不递归删除、不批量杀进程、凭据只传路径；不联网；遵守项目核定的资源上限。
- 再往下派子智能体时，把“开工”一句和本节原样带下去。
