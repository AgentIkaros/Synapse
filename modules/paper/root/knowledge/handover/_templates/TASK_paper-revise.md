<!-- 任务书模板（paper 模块 · S8 审稿意见修订与回流）。复制到交接目录 <日期>/TASK_paper-revise.md，把 <…> 换成实际值。 -->
你是【{{PROJECT_NAME}}】总控派出的审稿修订执行线，执行端：<独立会话 / 子智能体>。你现在是执行线，不是总控。
首行登记经项目授权使用的模型名和依据。论文起草与独立核查须使用不同家族的模型。
线名：paper-revise-r<N>

开工：先读 {{PROJECT_ROOT}}/AGENTS.md，照它的“开工清单”做完再动手。查不到就问，不猜。再读 `modules/paper/RULES.md`、`.synapse/skills/academic-paper-draft/SKILL.md` 第 4 节与 `paper/reviews/r<N>/tasks.json`。

## 目标
逐条落实 `paper/reviews/r<N>/tasks.json` 中指派给本线的 A 类修订条目（以及经用户裁决同意的 C 类条目）；若本轮包含已完成补实验的 B 类条目，先确认已刷新至最新 `release` 发布包（如 `<R02>`）与 `paper/latex/values.tex` 及更新图表，再同步修订文字表述。
交付物：
1. 修改后的授权章节 `.tex`；
2. 逐条回复表 `paper/reviews/r<N>/response_<短名>.md`（含：任务编号、意见摘要、定量回复说明、改前改后定位）。

## 硬约束
1. **绝不为迎合审稿人编造数据或夸大结论**；修订中如发现原标记 A 类条目实际缺实验或与 `confirmed` 证据冲突，立即停手改标 B/C 类并回报总控；
2. 任何数值更新只来自重新 `export` 的 `values.tex`（`\V{}`/`\Vn{}`），严禁手改字面数；
3. B 类补实验一律先经 `{{PYTHON}} -X utf8 ops/paper/review_bridge.py push-back --tasks paper/reviews/r<N>/tasks.json --pool auto/hypotheses.jsonl --db auto/results.sqlite` 回流 `autoloop` 跑完复现后，再进稿件。

## 范围
- 写入集：`<授权修改的 paper/latex/sections/*.tex>`、`paper/reviews/r<N>/response_<短名>.md`
- 不改：`auto/results.sqlite`、`releases/`、`paper/latex/values.tex`（由 `paper_bind.py` 生成）、未授权章节。

## 完成标准
1. 全部指派条目在 `response_<短名>.md` 一一闭环；
2. 运行 `{{PYTHON}} -X utf8 ops/paper/paper_audit.py run --round r<N>_post` 层 A 机械体检全绿（`passed: true`）。

## 回报
最后一条消息：第一行结论 + 交付物路径；不超过 5 行要点；一行“依据”；一行“度量”（关闭条数、转 B/C 类条数、层 A 复检结果）；最后“需要总控定的事”。中文。
提交：仅在已启用 `autocommit`、确认无并发写入且本地提交获明确授权时按范围执行。否则保留文件并回报变更清单。可用命令为 `{{PYTHON}} ops/autocommit.py done --line paper-revise-r<N> --what "完成第 <N> 轮审稿修订" --task paper-revise-r<N>`。
通知：仅在已装 `inbox` 且获准写入时使用下列命令，缺少条件时在当前会话回报状态、摘要和结果路径。
`{{PYTHON}} ops/inbox.py send --task paper-revise-r<N> --status DONE|BLOCKED|NEED_DECISION|FAILED --summary "<一两句>" --file paper/reviews/r<N>/response_<短名>.md`

## 固定条款
- 禁区：{{TEMPLATE_ROOT}}/user-level/privacy_guard.json 里列的目录，以及 project.json 的 guard.deny_paths，不读、不列、不搜、不复制、不改，shell 也不行。
- 不整盘搜索、不递归删除、不批量杀进程、凭据只传路径；不联网；遵守项目核定的资源上限。
- 再往下派子智能体时，把“开工”一句和本节原样带下去。
