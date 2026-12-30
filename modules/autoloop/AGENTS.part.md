## 怎么干活
- **自主迭代**：按总纲、假设池与机械门禁循环推进（默认最多 2 分支 worktree 并行、硬上限 3，单脚本 15 分钟且先 `--probe`，单轮 90 分钟）；到计划时长未收口时最多延长 10% 且不超 4 小时，延长期间只收口不开新题。结论升格 `confirmed` 前必须由另一分支或另一种子经 `repro_runner.py` 独立复现；每轮用 `kb.py agi-decide` / `agi-update` 留痕，触发转写作钩子后等待用户拍板，不自动写稿。有 `portfolio.json` 时按方向组合每 `portfolio_eval_every` 轮评估，大转向只写 pending 等拍板；联网检索只走 `search_broker.py`，未配 `approved_by` 时一律委托简报、不联网。
## 遇到这些事，读这些
- 用户说“自主迭代 N 小时”：先读 `modules/autoloop/README.md` 和 `ops/autoloop/OUTLINE_TEMPLATE.md`，用 `{{PYTHON}} ops/autoloop/auto_driver.py` 调度
- 示例参数不代表运行许可。真实调用须核模型、资源、人工授权和独立审查配置。所有止损建议均待用户确认。
