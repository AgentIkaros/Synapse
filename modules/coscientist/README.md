# 可选模块 coscientist：构思锦标赛（autoloop 的前置构思循环，缺省关闭）

## 干什么

借鉴 Google Co-Scientist 公开的多智能体分工（来源与对照见原套件根目录下的 `docs/co-scientist-对照.md`），在 autoloop 的假设池前面加一段构思循环：

生成 → 反思评审（初审 / 带检索的完整评审 / 深度核验 / 观察 / 模拟 / 对局复盘）→ 近似聚类（去重、分簇）→ 锦标赛（成对比较，Elo）→ 进化（只生新、不改旧）→ 元评审（反复问题回灌提示词，写研究综述）→ 监督统计（收敛与预算）→ 交出优胜者给 autoloop 去做实验。

只有一个脚本 `ops/autoloop/cosci.py`（纯标准库），做账本和机械规则；各角色的“想”由 autoloop 的监督/执行模型完成，再用子命令写回。复用 autoloop 已有部件：
- 假设记录、状态与 Elo 更新都走 `hyp_pool.py`（`add_hypothesis`、`update_hypothesis`、`pair_rank`），构思中的假设是 `proposed`，autoloop 的 `pick` 只选 `queued`，所以构思不会抢实验槽位；
- 完整评审的检索依据用 `search_broker.py` 的工单号或已核文献键（联网口径不变，仍由 `search_broker` 的三项配置把关）；
- 元评审可导出经验草稿，字段直接满足 `lesson_mgr.py register`；
- 交出后照旧走 `gate.py` 门禁与 `repro_runner.py` 复现关卡，`portfolio_mgr.py` 的方向配额照旧生效。

## 开关

装：`<python> ops/module.py install coscientist`（会先装 `autoloop`）；`research` 模块组也会装上它。装上后仍是关闭的。
开：在 `project.json` 的 `modules.coscientist.config` 把 `enabled` 改成 `true`。关闭时除 `status` 外所有子命令都拒绝，autoloop 行为与未装时完全一样。
卸：`<python> ops/module.py uninstall coscientist`；`auto/cosci/` 下的账本留着，不删。

## 一轮怎么走（监督模型照做）

1. `cosci.py plan --goal "<研究目标>"`：写研究计划配置，缺省五条评判标准 alignment、plausibility、novelty、testability、safety（可用 `--criterion` 换）。
2. 生成：监督按目标写出若干假设，逐条 `cosci.py add --title ... --claim ...`；用户自己的想法用 `--source scientist`，同样参赛。
3. 初审：`cosci.py review <id> --level initial --score novelty=7 ...`（不查文献，快筛）。均分低于 `pass_mean` 或任一项低于 `fail_floor` 即淘汰（池里改 `parked`）。
4. 完整评审：先用 `search_broker.py request` 开检索工单，拿到依据后 `review <id> --level full --search-ref SR-...`。不带依据会被拒。复杂假设再做 `deep_verify`（`--assumption-file` 给拆解后的假定清单，标明 fundamental 与 holds），根本性假定不成立即淘汰。观察评审用 `--level observation --outcome <结论>`，结论取 already_explained、other_more_likely、missing_piece、neutral、disproved 五类，disproved 即淘汰。只有完整评审通过的假设才进锦标赛（`tournament.requires_full_review`）。
5. `cosci.py cluster`：算相似图、分簇，相似度过 `dup_threshold` 的标为近重复，不再参赛。
6. `cosci.py schedule` 排对局（相近的、新来的、Elo 相近的、高分的优先；每条最多赛 `max_matches_per_hyp` 局），逐局判出胜负后 `cosci.py match --winner A --loser B --mode debate|single [--turns N] --rationale ... --issue ...`。两边都在前 `top_k_debate` 名的用多轮辩论（一般 3–5 轮，最多 `max_debate_turns` 轮），其余单轮；判胜负时不看评审里的分数，只比假设本身；判之前可交换两者顺序再比一次，结果一致才记，并加 `--order-swapped`。
7. 进化：父代须在锦标赛前 `evolve.parent_top_k` 名内，`cosci.py evolve --parent A [--parent B] --strategy grounding|feasibility|inspiration|combination|simplification|out_of_box --title ... --claim ...`，新假设从起始 Elo 重新比，父代不动。
8. `cosci.py meta-review [--lesson-draft x.json]`：写 `auto/cosci/meta_review.md`（反馈）和 `overview.md`（研究综述）。下一轮评审逐条用“给评审”的条目；生成与进化选用另一部分，避免过拟合。
9. `cosci.py stats --checkpoint`：记一次检查点，给出下一步建议（评审、完整评审、聚类、对局、进化与生成的权重）。前 `top_n` 名平均 Elo 在 `patience` 个检查点内涨幅低于 `min_gain`、且没有对局不足的假设，算进入平台期，先建议进化前几名；平台期内已经进化过仍不涨，才判收敛。到 `budget` 上限或所有参赛假设都赛满 `max_matches_per_hyp` 局也停。
10. 收敛后 `cosci.py promote`：通过完整评审、Elo 最高、每簇至多一条的前 `top_k` 条改为 `queued`，交 autoloop 去做实验与复现。

## 配置项（`modules.coscientist.config`）

| 键 | 说明 | 缺省 |
|---|---|---|
| `enabled` | 总开关 | `false` |
| `state_dir` / `pool` | 账本目录 / 假设池 | `auto/cosci` / `auto/hypotheses.jsonl` |
| `criteria` | 评判标准 | 五条，见上 |
| `pass_mean` / `fail_floor` | 门槛评审的均分线 / 单项底线（0–10 分） | `6.0` / `4.0` |
| `full_review_requires_search` | 完整评审必须带检索依据 | `true` |
| `proximity` | 连边阈值 / 近重复阈值（标题加声明的词与汉字二元组 Jaccard） | `0.35` / `0.8` |
| `tournament` | 辩论名额、每次排局数、最少对局数、Elo K 值、须过完整评审才参赛、每条最多对局数、辩论最多轮数 | `6` / `6` / `3` / `32` / `true` / `10` / `10` |
| `evolve.parent_top_k` | 进化父代须在前几名内 | `5` |
| `observation_outcomes` | 观察评审的五类结论 | 见上 |
| `convergence` | 前 N 名、耐心检查点数、最小涨幅 | `10` / `3` / `5.0` |
| `budget` | 假设数上限、对局数上限 | `60` / `400` |
| `promote` | 交出条数、每簇一条、须过完整评审 | `2` / `true` / `true` |

阈值是起步值，未经实测标定；项目跑过一轮后按 `stats` 和 `meta-review` 的结果再调。其中 `parent_top_k=5`、`max_debate_turns=10` 取自 Nature 补充材料 Note 8、Note 9.3；其余为本模块自定。

## 测试

`ops/autoloop/tests/test_cosci.py`，随模块装进项目；维护模板时由原套件的 `tools/run_tests.py` 运行。

## 版本记录

- **1.1.0**（2026-12-08）：按 Nature 补充材料 Note 8 伪代码与 Note 9 提示词对齐：完整评审通过才参赛；每条假设对局上限；排局加 Elo 相近项；辩论记轮数（上限 10）；平台期先进化、进化后仍不涨才判收敛；进化父代限前 5 名；观察评审五类结论，disproved 淘汰。并入 `research` 模块组（装上仍缺省关闭）。
- **1.0.0**（2026-12-08）：初版。
