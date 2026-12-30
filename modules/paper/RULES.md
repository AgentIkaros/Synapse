# 可选模块 paper：学术论文写作与审稿修订规则

装了这个模块的项目，在自主探索达到成熟度门槛准备写论文、或修订学术稿时照下面做。总控读 skill `paper-writing-pipeline`，起草与修订线读 skill `academic-paper-draft`；工具在 `ops/paper/`，用 `{{PYTHON}}` 跑；配置在 `project.json` 的 `modules.paper.config`。

## 硬规则

1. **立项门禁不绕过**：未通过 `paper_gate.py check` 或未经用户确认 `paper/PROPOSAL.md`（落盘 `paper/APPROVED.json`），不得启动正文起草。原因：探索数据未复核齐备就仓促动笔会导致大规模返工。
2. **主结论只引 `confirmed`（成立）结论**：
   - 论文主声明（Abstract、Introduction Contributions、Main Results、Conclusion）**只允许引用结果库 `auto/results.sqlite` 中状态为 `confirmed` 且通过独立复现（`repro_verified=1`）的结论**，每条主主张用 `% claim:<id>` 锚定；
   - `conditional`（附条件成立）结论如写入正文，必须紧随写明精确适用边界；
   - `preliminary`（初步支持）与探索性观察**禁止写进 Abstract 或主要贡献**，仅允许放入 Limitations / Future Work 并显式标明“初步观察（preliminary observation）”；
   - `refuted` 与 `negatives` 鼓励写入消融、失败分析与边界讨论。
3. **单一数源零手抄与图表强绑定**：
   - 起草前必用 `paper_bind.py freeze` 经 `release` 模块冻结发布包（如 `R01`）并导出 `paper/latex/values.tex`；正文定量数值统一写 `\V{key}` 或 `\Vn{key}`，禁止从日志或对话手抄数字；
   - 每张图与自动生成的表格必须在 `paper/figure_plan.json` 登记数据源（`results.sqlite` 查询或 `release` 键），一律由脚本出图制表，禁止手填表格数字。
4. **探索离线与成稿前 Bib-Verify 核实关**：
   - 探索与起草期间严守离线，严禁凭记忆编造 DOI、页码、卷期或不存在的论文；所有未核实文献统一写 `\cite{UNVERIFIED:<短键>}` 并记入分节 `bib_todo` 文件；
   - 定稿前运行 `bib_check.py collect` 生成统一待核清单 `paper/bib_todo.jsonl`，经用户同意后，由项目配置指定的执行者（`bib_verify.executor`，缺省 `coordinator`，可改为 `independent_verifier` 或由用户提供本地 `.bib`）执行**一次性只读联网元数据核对**（仅查 CrossRef / arXiv / Semantic Scholar 的作者、标题、年份、DOI，未核页码不写），结果写入 `paper/bib_verified.csv` 与 `paper/latex/references.bib`；
   - 模板脚本不包含任何自动联网请求代码；成稿前必须经 `bib_check.py scan` 确认 `UNVERIFIED == 0` 且台账完整。
5. **默认模型分工与跨家族自审**：
   - 默认分工（项目可在 `modules.paper.config.models` 覆盖）：立项构思与层 A 对抗自审用 `由项目指定`（或 `由项目指定`）；英文正稿起草与修稿用 `由项目指定`；中文实验报告与图表脚本用 `由项目指定`；
   - **起草模型与层 A 自审模型必须来自不同模型家族**，防止同模型互吹盲区。
6. **双层审稿与缺实验回流**：
   - **层 A（内置本地机械体检与独立自审）**：每次合稿/修稿后运行 `paper_audit.py run`（核查批准、主声明边界、`release` 单一数源一致性、Bib-Verify、图表绑定、跨模型家族与 `overleaf` 本地编译）。对标为 `SKIP` 的检查逐项说明未实测，另由获准的异家族模型做对抗自审；
   - **外部审稿钩子（缺省关闭）**：配置 `external_review_hook.enabled` 默认为 `false`；只有项目显式启用、层 A 全绿且**用户明确说出“审稿”**时才通过 `review_bridge.py external-review-hook` 生成触发请求。绝不将任何无许可证的外部审稿工具代码、提示词或脚本复制进项目仓库或成稿包；
   - **缺实验回流假设池**：审稿意见经 `review_bridge.py triage` 分为 A（文字/结构/澄清）、B（缺实验/消融/对照）、C（核心范围分歧交用户裁决）。凡 B 类缺实验，必须用 `review_bridge.py push-back` 回流到 `autoloop` 假设池 `auto/hypotheses.jsonl`（`origin="reviewer_major"`），走完先登记后计算、机械门禁与独立复现并升级 `release` 发布包（如 `R02`）刷新 `values.tex` 后再改稿，禁止编造数据；
   - 审稿-修订循环硬上限为 `max_review_rounds`（默认 3 轮），到上限即停并汇总未解分歧交用户。
7. **成稿包与发表红线**：系统只产出本地交付包 `paper/deliverables/<ver>/`（经层 A 全绿后由 `review_bridge.py pack` 生成），**永不自动投稿、永不自动 `git push`**；核心结论定稿与对外投稿必须由用户亲自确认和执行。

## 常用命令

```text
{{PYTHON}} -X utf8 ops/paper/paper_gate.py check --db auto/results.sqlite
{{PYTHON}} -X utf8 ops/paper/paper_gate.py propose --db auto/results.sqlite --out paper/PROPOSAL.md
{{PYTHON}} -X utf8 ops/paper/paper_bind.py freeze --db auto/results.sqlite --release-id R01 --tex-out paper/latex/values.tex
{{PYTHON}} -X utf8 ops/paper/bib_check.py collect --tex-dir paper/latex --out paper/bib_todo.jsonl
{{PYTHON}} -X utf8 ops/paper/paper_audit.py run --round r1 --tex-dir paper/latex --db auto/results.sqlite
{{PYTHON}} -X utf8 ops/paper/review_bridge.py push-back --tasks paper/reviews/r1/tasks.json --pool auto/hypotheses.jsonl
{{PYTHON}} -X utf8 ops/paper/review_bridge.py pack --ver v1.0 --audit paper/reviews/self_r1/audit_report.json --latex-dir paper/latex
```
