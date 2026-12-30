## 怎么干活
- **构思锦标赛（coscientist，缺省关闭）**：只有 `project.json` 里 `modules.coscientist.config.enabled` 为 `true` 才用；关闭时照常走 autoloop，不调 `cosci.py`。开启后，新假设先经 `{{PYTHON}} ops/autoloop/cosci.py` 走“初审 → 带检索依据的完整评审 → 近似聚类 → 锦标赛对局 → 进化 → 元评审”，只有 `promote` 交出的假设才改成 `queued` 进 autoloop 实验；进化只生成新假设、不改父代；每轮开始先读 `auto/cosci/meta_review.md`，把其中“给评审”的条目逐条用进评审，“给生成与进化”的条目选用；`stats` 报收敛或到预算后停止构思，转 `meta-review` 和 `promote`。完整评审的新颖性判断必须带 `search_broker` 工单号或已核文献键。
## 遇到这些事，读这些
- 开启或使用构思锦标赛：先读 `modules/coscientist/README.md`（各角色怎么做、何时调哪个子命令）
