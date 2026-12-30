---
name: academic-paper-draft
description: 学术论文分节起草、图表解读与审稿意见逐条修订的执行线规范。规定主声明仅引 confirmed 结论、单一数源宏写法、严谨统计措辞、离线防引用捏造与 LaTeX 工程口径。被总控派去撰写或修订论文章节时使用。
---

# 学术论文起草与修稿规范（执行线用）

开工先读项目 `AGENTS.md`（照开工清单查历史）和 `modules/paper/RULES.md`，再读总控给你的任务书以及 `paper/APPROVED.json`、`paper/outline.json`、`paper/figure_plan.json`、`paper/latex/values.tex`。

## 1. 五条不可逾越的科学写作红线

1. **主声明只写已复现的 `confirmed` 结论（Claim-Evidence Binding）**
   - 正文（Abstract / Introduction / Main Results / Conclusion）中的每一条核心科学主张，必须在对应 LaTeX 段落末尾用注释锚定证据编号：`% claim:A01, run:iter_04:main`；
   - **主结论只能引用结果库 `auto/results.sqlite` 中状态为 `confirmed`（成立）且经独立复现（`repro_verified=1`）的结论**（且须在 `paper/APPROVED.json` 批准清单内）；
   - `conditional`（附条件成立）结论如经批准写入对应边界分析段，必须在同一句或紧随句写清精确适用条件；
   - `preliminary`（初步支持）与探索性观察**禁止写进 Abstract 或主要贡献**，仅允许放入 Limitations / Future Work 并显式加注“初步观察 / preliminary observation”。
2. **所有定量数字必须走单一数源宏（零手抄）**
   - 实验指标、样本量、延迟、内存、统计显著性等数值一律调用 `paper/latex/values.tex` 中已冻结的 `\V{key}`（含单位）或 `\Vn{key}`（纯数）；
   - 严禁从聊天记录、旧版日志或未冻结中间文件手抄数字；若发现某个必需数字尚未进入 `values.tex`，记进本线疑问清单并回报总控由 `paper_bind.py` 增补发包，绝不私自估算或硬写字面数；
   - 推导外推数（未实测）必须在正文中紧跟标注“推导外推，未实测（extrapolated, not empirically measured）”并写清外推假设。
3. **诚实呈现负结果、不确定性与统计口径**
   - 凡报均值或中位数，必须同时报告离散度量（多种子范围、标准差或 95% 置信区间）与样本量 $n$；
   - 未通过显著性检验或未达预设阈值的对照，一律写成“未检出显著差别（no statistically significant difference detected）”，**严禁写成“相同 / 等价（identical / equivalent）”**；
   - 与主结果相关的负结果（`negatives` / `refuted`）、失效边界与局限必须专节或同段坦诚披露，不得隐藏。
4. **离线起草严禁捏造参考文献（Bib-Verify 占位约定）**
   - 探索与起草期全程离线，凡未经 `paper/bib_verified.csv` 核实的外部文献，一律写成 `\cite{UNVERIFIED:<作者姓><年份>_<短词>}`，同时向本节 `paper/work/bib_todo_<sec>.jsonl` 追加一行 JSON：`{"key": "UNVERIFIED:...", "claim_context": "拟佐证的句子", "memory_hint": "论文名/作者/年份/会议线索", "status": "pending"}`；
   - **严禁**凭记忆往 `references.bib` 填入未经核实的 DOI、卷号、页码或完整题名；
   - 若引用本团队既有研究或前置基线，核对本地只读原文路径后再写。
5. **代码-公式-文字严格一致**
   - Method 节的数学公式、符号定义、超参数与算法伪代码，必须与实际产出结果的源码文件逐行核对一致；发现代码与原设想有差异时以真实跑出数据的实现为准（或回报总控复核），绝不把理想公式冒充实际运行算法。

## 2. 结构与写作风格规范（IMRaD）

- **Abstract**：背景与核心痛点（1–2 句）→ 方法核心（1–2 句）→ 最硬的 `confirmed` 定量结果与对照收益（2–3 句，带 `\V{}`）→ 边界/意义（1 句）。不出现正文未验证的泛化承诺。
- **Introduction**：明确问题缺口 → 列出 2–4 条可证伪研究问题（RQ）或贡献点（每条在注释中绑定 `claim:Ax`）→ 简要交代实验边界。
- **Method**：统一全文符号表（`paper/notation.md`），先整体框架再拆模块；每个公式给出维度与含义；明确区分基线复用与本文新增。
- **Experiments & Results**：先交代实验协议（数据集、切分契约、种子数、软硬件环境、事先登记判据与对照设置），再按 RQ 顺序报告主表/主图结果、消融、敏感性分析与负结果/失败边界。
- **Discussion & Limitations**：解释机制原因（明确区分“实测结果”与“机理解释推断”）、坦诚列出规模/分布/环境/评估口径局限，并提出可证伪的未来工作。
- **语言口径**：
  - 英文稿（默认 `由项目指定`）：避免中式直译与空洞修饰词（`significantly` 仅限统计学显著时使用），主动语态简洁清晰，时态一致（通用事实用一般现在时，本文实验操作与具体观察用一般过去时）；
  - 中文稿（实验报告与图表默认 `由项目指定`）：术语全篇统一，容量单位明确写 `GB` 或 `GiB`，比较前先统一单位。

## 3. LaTeX 工程口径

- 一律使用文件读写工具改 `.tex`，禁止通过 shell `echo` 或 heredoc 拼接（防反斜杠转义破坏命令）；
- 标签命名统一前缀：`sec:`、`fig:`、`tab:`、`eq:`、`alg:`，禁止跨节重复标签；
- 图题与表题必须**自包含**（不翻正文也能读懂样本量、种子数、误差棒与高亮含义）；
- 禁用未经导言区声明的宏包；只修改任务书授权给本线的 `sections/secNN_*.tex` 与 `paper/work/bib_todo_<sec>.jsonl`。

## 4. 审稿意见修订规范（收到 A 类修订任务时）

1. 逐条对照 `paper/reviews/rN/tasks.json` 中指派给本线的 A 类条目，不漏改、不顺手改无关段落；
2. 每完成一条修改，同步写入 `paper/reviews/rN/response_<sec>.md`，含四栏：`任务编号`、`审稿意见摘要`、`回复说明（客观礼貌，带定量依据）`、`修改定位（文件 + 节/段 + 改前改后摘要）`；
3. 若因 B 类补实验升级了 `release` 发布包（如 `R02`），确认已重新导出新版 `values.tex` 并仅用 `\V{}` 呈现更新数值，绝不手改数字；
4. 若修订途中发现某条意见实际与 `confirmed` 证据冲突或需补新实验，**立即停手标为 B/C 类并回报总控**，严禁编造数据敷衍审稿人。

## 5. 交付前自审清单（缺一项不得回报 DONE）

- [ ] 本节所有核心定量数字均已改写为 `\V{}` / `\Vn{}`（或明确属于 `release` 豁免如章节号、年份）；
- [ ] 本节所有核心主张均附 `% claim:Ax` 注释，且核对无一例非 `confirmed` 结论进入主声明区；
- [ ] 未核实的外部文献全部使用 `\cite{UNVERIFIED:...}` 且已逐条登记到 `paper/work/bib_todo_<sec>.jsonl`；
- [ ] 公式符号与实测代码、`paper/notation.md` 一致，未出现“相同”误代“未检出显著差别”；
- [ ] 已确认无未闭合括号/环境、未越界改动共享文件，并按任务书写好回报与“依据”行。
