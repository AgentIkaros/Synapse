# 可选模块 paper：学术论文写作与审稿修订流水线

## 干什么、什么时候需要

科研项目在自主探索（`autoloop`）攒够经独立复现核验的实验数据后，需要把结果整理为结构严谨、数字零偏差、引用零捏造、可复现的学术论文（或技术长报告）时安装本模块。

本模块完全使用 Python 3.10+ 标准库，**不包含任何联网请求代码，也不包含任何第三方无许可证审稿资产**。它把论文产出固化为 9 个可检查的阶段：

1. **立项门禁与数源冻结（S1）**：`ops/paper/paper_gate.py` 对接 `autoloop` 的 `auto/results.sqlite` 核验成熟度并产出 `paper/PROPOSAL.md`；用户拍板确认后落盘 `paper/APPROVED.json`，再由 `ops/paper/paper_bind.py freeze` 经 `release` 模块冻结单一数源（如 `R01`）并导出 `paper/latex/values.tex`。
2. **大纲与证据蓝图（S2）**：编写 `paper/outline.json`（研究问题、贡献点与 `claim_ids` 绑定、节页预算），由 `paper_gate.py validate-outline` 机械拦截任何非 `confirmed` 结论进入主贡献。
3. **图表绑定与脚本出图（S3）**：编写 `paper/figure_plan.json`（每张图/表绑定 `results.sqlite` 查询或 `release` 键）与 `paper/scripts/make_figs.py`，由 `paper_bind.py check-figures` 核验图表产物齐全且全部有数源绑定。
4. **分节起草（S4）**：总控按 skill `paper-writing-pipeline` 分节派线，起草线按 skill `academic-paper-draft` 写作；主声明只引用结果库中 `confirmed`（成立）结论，定量数字一律用 `\V{key}` / `\Vn{key}`，未核实文献统一写 `\cite{UNVERIFIED:<短键>}` 并追加进分节 `bib_todo` 文件。
5. **合稿与参考文献核实关 Bib-Verify（S5）**：探索与起草期全程离线；合稿时运行 `ops/paper/bib_check.py collect` 汇总待核清单 `paper/bib_todo.jsonl`；定稿前由配置指定的执行者（`coordinator` 或 `independent_verifier`，也可由用户提供本地 `.bib`）做**一次只读联网元数据核对**（仅查 CrossRef / arXiv / Semantic Scholar 的作者、标题、年份、DOI），结果写入 `paper/bib_verified.csv` 与 `paper/latex/references.bib`，并由 `bib_check.py scan` 确认 `UNVERIFIED == 0`。
6. **层 A 机械体检与跨模型对抗自审（S6）**：运行内置本地机械体检 `ops/paper/paper_audit.py run`，串行校验批准凭证、主声明 `confirmed` 边界、`release` 单一数源一致性（含 `values.tex` 校验与 `release.py scan --strict`）、Bib-Verify 清零、图表绑定、起草/自审跨模型家族约束，以及 `overleaf` 模块本地编译检查。需要另备本地编译工具并配置 `compile_cmd`，标为 `SKIP` 的检查须按未实测回报。随后由总控在授权范围内另派异家族模型出对抗自审报告（只出意见不改稿）。
7. **外部审稿钩子（S7，缺省关闭）**：模板只提供标准钩子协议 `ops/paper/review_bridge.py external-review-hook`。缺省关闭（`enabled: false`）；只有当项目显式开启、层 A 全绿、且**用户明确说“审稿”**时才产出钩子调用清单，绝不在模板或项目内附带外部无许可证审稿工具。
8. **审稿分流、补实验回流与修稿（S8）**：`review_bridge.py triage` 将审稿意见按 A（文字/结构/澄清）、B（缺实验/消融/对照）、C（核心范围分歧交用户）三路分流（循环硬上限默认 3 轮）。凡 B 类缺实验，`review_bridge.py push-back` 自动写入 `autoloop` 假设池 `auto/hypotheses.jsonl`（`origin="reviewer_major"` 获最高优先级加成），跑完实验升级 `release` 包（`R02`）并刷新 `values.tex` 与图表后再修订稿件。
9. **终审与成稿交付包（S9）**：层 A 复跑全绿后，`paper_bind.py checklist` 生成三合一自动核对表，`review_bridge.py pack` 打包 `paper/deliverables/<ver>/`（`manuscript.pdf`、`latex_source.zip`、`release_Rxx/`、`核对表_自动生成.md`、`response_to_reviewers.md`、`MANIFEST.json`）。系统永不自动投稿、永不自动 `git push`。

## 一句话装、卸

- 新建科研闭环项目：使用模块组 `research`（`coordinator` 加 `autoloop`、`coscientist`、`release`、`overleaf`、`paper`）。
- 在本版生成的工程内安装：`<python> ops/module.py install paper`（会自动补齐依赖 `kb`、`autoloop`、`release`、`overleaf`）。
- 卸载：`<python> ops/module.py uninstall paper`（模块文件挪进 `modules/_removed/`，已产出的 `paper/` 数据不动）。

单装 `paper` 不含 `autocommit`、`inbox` 或 `dispatch`。任务书中的提交和通知按已安装模块及授权选用。缺少前两者时，保留工作文件、列出变更并用当前会话回报。未配派活宿主时，由负责人手工核对分工与独立审查。模型服务、编译器、网络访问与提交权限均需单独确认。

## 装进项目后多了什么

- `modules/paper/RULES.md`：论文阶段硬规则正本；`AGENTS.md` 自动追加规则摘要与指针。
- `.synapse/skills/paper-writing-pipeline/SKILL.md`：总控用 9 阶段论文流水线 skill。
- `.synapse/skills/academic-paper-draft/SKILL.md`：起草与修稿执行线用学术写作 skill。
- `knowledge/handover/_templates/TASK_paper-*.md`：5 份标准任务书模板（立项规划、分节起草、Bib-Verify、层 A 对抗自审、审稿修订）。
- `ops/paper/`：6 个纯标准库脚本（`paper_common.py`、`paper_gate.py`、`paper_bind.py`、`bib_check.py`、`paper_audit.py`、`review_bridge.py`）。

## 默认配置项（`project.json` 的 `modules.paper.config`，项目可覆盖）

| 配置键 | 缺省值 | 说明 |
|---|---|---|
| `paper_dir` / `latex_dir` / `deliverables_dir` | `paper` / `paper/latex` / `paper/deliverables` | 论文工作区、LaTeX 源码与成稿交付包目录 |
| `results_db` / `hypotheses_pool` | `auto/results.sqlite` / `auto/hypotheses.jsonl` | 对接 `autoloop` 的结果库与假设池路径 |
| `min_confirmed_claims` / `min_retro_rounds` | `3` / `1` | 立项成熟度门槛（已复现 `confirmed` 结论数与复盘轮数） |
| `require_repro_verified` / `only_confirmed_in_main` | `true` / `true` | 主声明只允许已通过独立复现的 `confirmed` 结论 |
| `allow_preliminary_in_main` | `false` | 禁止 `preliminary` 进入正文主声明（仅可放局限/未来工作） |
| `max_review_rounds` | `3` | 审稿-修订循环硬上限 |
| `models.propose_and_outline` / `models.self_review` | `由项目指定`（备选 `由项目指定`） | 立项构思与层 A 对抗自审默认模型 |
| `models.draft_en` / `models.revise_en` | `由项目指定` | 英文正稿起草与修稿默认模型 |
| `models.report_zh_and_figures` | `由项目指定` | 中文实验报告与图表脚本默认模型 |
| `models.require_cross_family_review` | `true` | 强制起草模型与层 A 自审模型跨家族隔离 |
| `bib_verify.executor` | `coordinator` | 成稿前一次性只读联网核实的执行者（可配 `coordinator` / `independent_verifier` / `owner_local_bib`） |
| `bib_verify.allowed_sources` | `["CrossRef", "arXiv", "Semantic Scholar"]` | 允许检索的只读学术元数据来源（`auto_fetch` 恒为 `false`） |
| `external_review_hook.enabled` | `false` | 外部审稿钩子缺省关闭；仅开启、层 A 全绿且用户明示说“审稿”时触发 |

## 常用命令速查

```text
<python> -X utf8 ops/paper/paper_gate.py check --db auto/results.sqlite
<python> -X utf8 ops/paper/paper_gate.py propose --db auto/results.sqlite --out paper/PROPOSAL.md
<python> -X utf8 ops/paper/paper_gate.py approve --db auto/results.sqlite --claims A1,A2,A3 --venue "Target Venue" --lang en --page-budget 8 --out paper/APPROVED.json
<python> -X utf8 ops/paper/paper_gate.py validate-outline --outline paper/outline.json --figure-plan paper/figure_plan.json --db auto/results.sqlite --approved paper/APPROVED.json
<python> -X utf8 ops/paper/paper_bind.py freeze --db auto/results.sqlite --release-id R01 --tex-out paper/latex/values.tex
<python> -X utf8 ops/paper/paper_bind.py check-claims --tex-dir paper/latex --db auto/results.sqlite --approved paper/APPROVED.json
<python> -X utf8 ops/paper/paper_bind.py check-figures --figure-plan paper/figure_plan.json --tex-dir paper/latex
<python> -X utf8 ops/paper/bib_check.py collect --tex-dir paper/latex --out paper/bib_todo.jsonl
<python> -X utf8 ops/paper/bib_check.py scan --tex-dir paper/latex --bib paper/latex/references.bib --ledger paper/bib_verified.csv
<python> -X utf8 ops/paper/paper_audit.py run --round r1 --tex-dir paper/latex --db auto/results.sqlite
<python> -X utf8 ops/paper/review_bridge.py external-review-hook --audit paper/reviews/self_r1/audit_report.json --pdf paper/build/draft_v1.pdf --owner-trigger "<用户原话>"
<python> -X utf8 ops/paper/review_bridge.py triage --review-md paper/reviews/r1/review.md --round r1 --out paper/reviews/r1/tasks.json
<python> -X utf8 ops/paper/review_bridge.py push-back --tasks paper/reviews/r1/tasks.json --pool auto/hypotheses.jsonl --db auto/results.sqlite
<python> -X utf8 ops/paper/review_bridge.py pack --ver v1.0 --audit paper/reviews/self_r1/audit_report.json --latex-dir paper/latex --out-dir paper/deliverables/v1.0
```

## 已有项目接入步骤

详见模板 `legacy/MIGRATION.md` 第 12 步。

## 版本记录

- **1.0.0**（2026-12-03）：初版，提供论文 9 阶段纯标准库工具链（立项、大纲、数源与图表绑定、起草检查、Bib-Verify 待核收集与校验、层 A 机械体检、外部审稿钩子、三路分流与 B 类补实验回流 `autoloop`、成稿打包），以及 `paper-writing-pipeline`、`academic-paper-draft` 两套 skill 与 5 份任务书模板。

模型字段默认留空。实际使用前须在 modules.paper.config.models 或相应审核参数中填写经授权的模型，缺少起草或复核模型时不能通过跨家族检查。independent_verifier 表示外部独立核查人，旧执行者标识仅作历史输入，不附服务。不得用样例自证独立性。

## Restricted host boundary

执行适配与模型来源采用显式允许集合；未注册的来源不能进入执行或独审，不自动替换模型。同族独审仍拒绝。模型配置保持显式提供，未配置不进入真实执行。Google Antigravity、Codex、DSH 等受支持宿主的原授权与权限条件不因此扩大或撤销；其他限制见根许可。
