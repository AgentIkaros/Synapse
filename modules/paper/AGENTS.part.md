## 怎么干活
- **学术论文流水线**：立项前跑 `{{PYTHON}} ops/paper/paper_gate.py check` 并等用户拍板写入 `paper/APPROVED.json`；论文主结论只引用结果库中状态为 `confirmed` 且已复现的结论，定量数字一律从 `release` 单一数源宏 `\V{}` / `\Vn{}` 取；离线起草禁止编造文献，未核条目用 `\cite{UNVERIFIED:...}` 占位并在定稿前经 Bib-Verify 核实清零；起草与层 A 自审使用不同家族模型；外部审稿钩子缺省关闭，仅在用户明确说“审稿”时触发；审稿发现缺实验一律回流 `autoloop` 假设池。永不自动投稿或 `git push`。
## 遇到这些事，读这些
- 自主探索攒够数据准备写论文、核实参考文献或审稿修稿：读 `modules/paper/RULES.md` 与 skill `paper-writing-pipeline`（起草与修订线读 `academic-paper-draft`）
