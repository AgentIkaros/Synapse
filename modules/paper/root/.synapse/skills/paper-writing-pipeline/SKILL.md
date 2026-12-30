---
name: paper-writing-pipeline
description: 科研项目在自主探索攒够复现数据后，统筹论文立项、单一数源冻结、大纲与图表规划、分节起草、Bib-Verify 参考文献核实、层 A 机械体检与跨模型自审、外部审稿钩子与补实验回流及成稿打包的总控流水线。当探索触发转写作钩子，或用户说“整理成论文”“开始写论文”“按论文流水线出稿”时使用。
---

# 学术论文写作与审稿闭环流水线（总控用）

先照项目 `AGENTS.md` 与 `modules/paper/RULES.md` 执行；本 skill 只管论文阶段的分工、门禁、防幻觉与审稿修订闭环。工具在 `ops/paper/`，任务书模板在 `knowledge/handover/_templates/TASK_paper-*.md`，写作执行规范在 skill `academic-paper-draft`。

单装 `paper` 不含 `inbox` 和 `autocommit`。无收件箱时在当前会话回报。分工和模型调用须由获准的宿主或负责人安排，脚本不会代为派发。

## 0. 立项前先问清（一次问完，已定过的不重问）

先运行 `{{PYTHON}} -X utf8 ops/paper/paper_gate.py check --db auto/results.sqlite` 并生成 `paper/PROPOSAL.md`，向用户一次确认以下 6 项（每项附推荐）：

1. **论文定位与目标刊物/会议**（如期刊长文、会议 8～9 页正稿、技术长报告）及页数预算（写入 `overleaf` 模块 `page_budget`）；
2. **输出语种与拼写规范**（英文美式/英式，或中文学术稿）；
3. **核心结论边界**：从 `paper/PROPOSAL.md` 中仅列出的 `confirmed`（已复现）结论挑选纳入主声明的 `claim_ids` 与排除项（`preliminary` 禁止进主声明，仅可放局限/未来工作）；
4. **排版模板与交付物**：官方 LaTeX 模板（版权归出版商的 `.cls` 由用户指定来源并同意后放入 `vendor/`）、是否需要同步出 Word；
5. **参考文献核实关（Bib-Verify）授权与执行者**：探索与起草期全程离线；确认定稿前是否授权由项目配置的执行者（默认 `coordinator`，可配为 `independent_verifier`，或由用户提供本地 `.bib`）对 `paper/bib_todo.jsonl` 做一次只读联网元数据核对（仅查 CrossRef / arXiv / Semantic Scholar 的作者、标题、年份、DOI）；
6. **模型分工与审稿层**（默认配置可在 `project.json` 的 `modules.paper.config` 调整）：
   - 立项构思与层 A 对抗自审：`由项目指定`；
   - 英文正稿起草与修稿：`由项目指定`；
   - 中文实验报告与图表脚本：`由项目指定`；
   - 起草与自审必须跨模型家族隔离；外部审稿钩子缺省关闭，仅在用户明示说“审稿”时触发。

每条拍板当场用 `kb.py decide` 记入决定库，确认后运行 `paper_gate.py approve` 落盘 `paper/APPROVED.json`。

## 1. 九阶段流程与分工

| 阶段 | 做什么 | 执行线与写入隔离 | 模型分工（需配置） | 放行标记 |
|---|---|---|---|---|
| **S1 立项与数源冻结** | `paper_gate.py propose` → 用户拍板 `paper_gate.py approve` → `paper_bind.py freeze --release-id R01` 经 `release` 冻结单一数源并导出 `paper/latex/values.tex` | 总控 + 确定性脚本 | 确定性脚本 + 用户确认 | `paper/APPROVED.json`、`releases/CURRENT` |
| **S2 大纲与证据蓝图** | 产出 `paper/outline.json`（研究问题、贡献点绑定 `confirmed` `claim_ids`、节页预算），跑 `paper_gate.py validate-outline` 机械拦截越权结论 | 1 条构思架构线（任务书 `TASK_paper-propose.md`） | `由项目指定` | `paper/OUTLINE.READY` |
| **S3 图表绑定与出图** | 产出 `paper/figure_plan.json`（每张图/表绑定 `results.sqlite` 查询或 `release` 键）与 `paper/scripts/make_figs.py` 生成矢量图（`.pdf`）和自动 `.tex` 表；先试出 2 张代表图给用户核风格再全量，跑 `paper_bind.py check-figures` | 1 条图表线（只写 `paper/scripts/`、`paper/latex/figures/`、`paper/latex/tables/`） | `由项目指定` | `paper/FIGS.READY` |
| **S4 分节起草** | 按节派独立写作线（读 skill `academic-paper-draft`、任务书 `TASK_paper-draft.md`）；主结论仅引用 `confirmed` 并锚定 `% claim:Ax`，定量数一律写 `\V{}`/`\Vn{}`，未核引用统一 `\cite{UNVERIFIED:<短键>}` 并写入分节 `bib_todo` | 每节 1 条写作线（只写各自 `sections/secNN_*.tex` 与 `work/bib_todo_secNN.jsonl`） | 英文 `由项目指定`；中文实验节 `由项目指定` | `paper/work/done/secNN.DONE` |
| **S5 合稿与 Bib-Verify** | 合并各节与 `bib_check.py collect` 生成 `paper/bib_todo.jsonl` 与核实简报；经用户同意由配置的执行者（`coordinator` 或 `independent_verifier`）一次性只读联网核对元数据（CrossRef / arXiv / Semantic Scholar）落盘 `references.bib` + `bib_verified.csv`（未核页码不写），`bib_check.py scan` 确认 `0 UNVERIFIED` | 1 条合稿线 + 配置指定的只读核查执行者（任务书 `TASK_paper-bib-verify.md`） | 合稿 `由项目指定`；核查按 `bib_verify.executor` 配置 | `paper/BIB.VERIFIED`、`paper/DRAFT_V1.READY` |
| **S6 层 A 体检与对抗自审** | 运行 `paper_audit.py run --round r1`（批准凭证、主声明 `confirmed` 边界、`values.tex` 逐键校验、`release.py scan --strict` 零旧数/零不符、Bib-Verify 清零、图表绑定、跨模型家族、`overleaf` 本地编译）→ 派**异家族模型**做对抗自审（任务书 `TASK_paper-self-review.md`，只出意见不改稿） | 确定性脚本 + 1 条独立自审线 | 异于起草模型的强推理模型（`由项目指定`） | `paper/reviews/self_r1/audit_report.json`（`passed: true`） |
| **S7 外部审稿钩子（可选）** | 缺省关闭（`external_review_hook.enabled=false`）；仅当项目本地配置开启、层 A 全绿且**用户明确说出“审稿”**时，跑 `review_bridge.py external-review-hook` 生成触发清单交外部审稿能力，严禁复制外部无许可证工具文件入库 | 总控确认触发词 + 外部审稿能力 | 按外部配置 | `paper/reviews/external_hook_rN.json` |
| **S8 分流、补实验回流与修稿** | 跑 `review_bridge.py triage` 将意见分为 A（文字/结构/澄清）、B（缺实验/消融/对照）、C（核心范围分歧）；A 类派修订线改稿并写逐条回复表（任务书 `TASK_paper-revise.md`）；B 类跑 `review_bridge.py push-back` 回流 `autoloop` 假设池（`origin=reviewer_major`），跑完发新版 `release` 包（`R02`）刷新 `values.tex` 与图表再改稿；C 类汇总交用户裁决。**循环硬上限 ≤ 3 轮** | A 类→修订线；B 类→`autoloop` 闭环；C 类→用户裁决 | 修订 `由项目指定`（英文）/ `由项目指定`（中文）；补实验沿用 `autoloop` 双模型 | `paper/reviews/rN/CLOSED` |
| **S9 终审与成稿交付包** | 复跑 `paper_audit.py` 全绿 → `review_bridge.py pack --ver v1.0` 生成 `paper/deliverables/<ver>/`（含 PDF、`latex_source.zip`、`release_Rxx/`、`核对表_自动生成.md`、`response_to_reviewers.md`、`MANIFEST.json`）；**总控亲自抽查成稿 PDF 图表与首页/尾页**后交用户终审 | 1 条打包线 + 总控抽查 | `由项目指定` + 确定性脚本 | `paper/deliverables/<ver>/MANIFEST.json` |

## 2. 并发与防幻觉硬经验

1. **写入严格隔离**：分节起草期间，各线只写各自 `sections/secNN_*.tex` 与分片 `paper/work/bib_todo_secNN.jsonl`，严禁并发修改 `main.tex`、`references.bib`、`values.tex`；并发期间不跑 `autocommit`。阶段末由总控核对变更。仅在模块已启用且本地提交获明确授权时，才可按授权提交。否则保留文件并回报变更清单。
2. **先冻数源、先出图，再写正文**：严禁在实验结果库未冻包、图表未落盘前动笔。每张图的矢量 PDF 与自动 `.tex` 表就位后，写作线直接引用 `\V{key}` 与 `\ref{fig:...}`。
3. **回报是说法，不是证据**：写作线报“数字零偏差、编译通过”一律以 `paper_audit.py` 输出的 JSON 与本地编译 PDF 为准；交付前总控抽查编译日志、PDF 页数、随机 5 个 `\V{}` 渲染值及图表文字层。
4. **跨家族隔离与修订上限**：起草模型与层 A 自审模型必须跨家族（由 `paper_audit.py` 机械核验）；审稿-修订循环硬上限 3 轮，对削弱严谨性或超出实证范围的 C 类意见坚决交用户裁决，不迎合夸大结论。
5. **外部审稿严格隔离**：任何外部无许可证审稿资产绝不复制进本项目仓库、模板或成稿交付包；外部审稿钩子缺省关闭，仅在用户明示“审稿”后触发。

## 3. 终审交付清单（全项必过）

- [ ] `paper_audit.py` 全绿：批准凭证有效；主声明 0 越权引用非 `confirmed` 结论；`values.tex` 与现行 `release` 一致且 `release.py scan --strict` 0 旧数/0 不符；`bib_check.py` 0 `UNVERIFIED` / 0 缺定义 / 0 台账缺项；起草与自审跨家族；
- [ ] 本地 LaTeX 编译 0 error、0 未定义引用、0 重复标签、页数符合 `page_budget`、overfull 达标；
- [ ] `latex_source.zip` 在独立干净目录解压可复现编译同名 PDF；
- [ ] 自动生成 `核对表_自动生成.md`（正文数字溯源 + Claim-Evidence 映射 + 参考文献核实来源）；
- [ ] 所有 B 类审稿补实验均经 `review_bridge.py push-back` 回流 `autoloop` 完成先登记后计算、门禁与独立复现，并升级至最新 `release` 编号；
- [ ] 已明确提示用户：**论文核心结论与任何对外投稿/上传须由用户亲自确认与执行**（系统永不自动投稿、永不自动 `git push`）。
