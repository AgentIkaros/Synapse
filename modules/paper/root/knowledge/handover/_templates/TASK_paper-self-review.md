<!-- 任务书模板（paper 模块 · S6 层 A 跨模型对抗自审）。复制到交接目录 <日期>/TASK_paper-self-review.md，把 <…> 换成实际值。 -->
你是【{{PROJECT_NAME}}】总控派出的层 A 对抗自审线，执行端：<独立会话 / 子智能体>。你现在是执行线，不是总控。
首行登记经项目授权使用的模型名和依据。论文起草与独立核查须使用不同家族的模型。
线名：paper-self-review-r<N>

开工：先读 {{PROJECT_ROOT}}/AGENTS.md，照它的“开工清单”做完再动手。查不到就问，不猜。再读 `modules/paper/RULES.md` 与 `paper/reviews/self_r<N>/audit_report.json`。

## 目标
在层 A 机械体检（`paper_audit.py`）全绿的基础上，从严谨同行评审视角对当前稿件（`paper/latex/` 及对应 `paper/build/draft_v<N>.pdf`）执行**对抗式批判自审**，只出结构化意见、**不直接改稿**。
交付物：`paper/reviews/self_r<N>/self_review_r<N>.md`（每条意见按 `[A]` / `[B]` / `[C]` 标记以便 `review_bridge.py triage` 自动分流）。

## 自审六大检查维度
1. **声明-证据边界**：核对摘要、贡献点与结论是否有任何过度泛化、暗示因果或把 `preliminary`/附条件结果写成普适结论之处；
2. **方法与实现一致性**：核对 Method 公式、符号、超参数与实测实验脚本是否一致；
3. **对照与消融完整性**：检出缺失基线、缺消融、单种子或潜在混杂因素（须补实验的标 `[B-major]`）；
4. **统计严谨性与负结果披露**：核对是否报了离散度量与样本量、有无把“未检出显著差别”误写成“相同”、是否诚实呈现失效边界；
5. **图表自包含性与逻辑清晰度**：核对图题/表题是否脱离正文仍可读懂、论证链是否跳跃（文字/结构类标 `[A-minor]` 或 `[A-major]`）；
6. **核心范围与定位分歧**：涉及删改核心主张或重定义研究范围的意见标 `[C-major]` 交用户裁决。

## 范围
- 写入集：`paper/reviews/self_r<N>/self_review_r<N>.md`
- 不改：`paper/latex/` 任何源码、`auto/`、`releases/`、`paper/APPROVED.json`。

## 完成标准
1. 输出文件包含按 `[A]` / `[B]` / `[C]` 标记的逐条意见，每条指明文件/节定位与可验证的改进标准；
2. 运行 `{{PYTHON}} -X utf8 ops/paper/review_bridge.py triage --review-md paper/reviews/self_r<N>/self_review_r<N>.md --round r<N> --out paper/reviews/r<N>/tasks.json` 可无错解析。

## 回报
最后一条消息：第一行结论 + 交付物路径；不超过 5 行要点；一行“依据”；一行“度量”（A/B/C 三类意见条数与主要风险点）；最后“需要总控定的事”。中文。
提交：仅在已启用 `autocommit`、确认无并发写入且本地提交获明确授权时按范围执行。否则保留文件并回报变更清单。可用命令为 `{{PYTHON}} ops/autocommit.py done --line paper-self-review-r<N> --what "完成第 <N> 轮层 A 对抗自审" --task paper-self-review-r<N>`。
通知：仅在已装 `inbox` 且获准写入时使用下列命令，缺少条件时在当前会话回报状态、摘要和结果路径。
`{{PYTHON}} ops/inbox.py send --task paper-self-review-r<N> --status DONE|BLOCKED|NEED_DECISION|FAILED --summary "<一两句>" --file paper/reviews/self_r<N>/self_review_r<N>.md`

## 固定条款
- 禁区：{{TEMPLATE_ROOT}}/user-level/privacy_guard.json 里列的目录，以及 project.json 的 guard.deny_paths，不读、不列、不搜、不复制、不改，shell 也不行。
- 不整盘搜索、不递归删除、不批量杀进程、凭据只传路径；不联网；遵守项目核定的资源上限。
- 再往下派子智能体时，把“开工”一句和本节原样带下去。
