# Google Co-Scientist 与 autoloop v3 对照

本项目参考 Google Co-Scientist 的公开资料，借鉴其多智能体架构改进科研闭环，不接入该服务。对应的可选模块 `modules/coscientist/` 默认关闭。

## 一、资料清单

以下为公开资料题录与历史查阅时间，仅作设计参考。获取全文和复用素材须另核授权。

| 代号 | 资料 | 网址 | 抓取时间（UTC） |
|---|---|---|---|
| N | Nature 论文《Accelerating scientific discovery with Co-Scientist》，Nature 655:487–496，2026-05-19 发表，开放获取 | https://www.nature.com/articles/s41586-026-10644-y | 2026-12-08T03:23:27Z |
| B | DeepMind 博客《Co-Scientist: A multi-agent AI partner to accelerate research》，2026-05-19 | https://deepmind.google/blog/co-scientist-a-multi-agent-ai-partner-to-accelerate-research | 2026-12-08T03:23:20Z |
| S | Nature 论文补充材料（Supplementary Information PDF，Notes 1–12；本文只用 Note 8 伪代码、Note 9 提示词） | https://static-content.springer.com/esm/art%3A10.1038%2Fs41586-026-10644-y/MediaObjects/41586_2026_10644_MOESM1_ESM.pdf | 2026-12-08T03:36:35Z |
| C | Google Cloud 文档《Accelerate research and development with Co-Scientist agent》（Gemini Enterprise，页面标注 2026-12-03 更新） | [Google Cloud 文档](https://docs.cloud.google.com/gemini/enterprise/docs/co-scientist-and-alphaevolve) （页内跳转链接指向 `.../docs/co-scientist`） | 2026-12-08T03:23:29Z |

下文“N·Methods·Ranking agent”这类写法表示“资料 N 的 Methods 部分 Ranking agent 小节”；“S·Note 9.3”表示补充材料第 9.3 节。补充材料 PDF 转成文字时表格排版有错位，引用以能读通的句子为准。

## 二、它的角色与流程

### 2.1 总体结构

- 四个部件：自然语言交互界面、异步任务框架、一组专职智能体、持久的上下文记忆（N·Methods·Overview of Co-Scientist architecture）。
- 监督（Supervisor）智能体管理工作队列，给各专职智能体分配工作进程和算力；专职智能体是由它协调的“工人”（N·Methods·Overview；C·How it works；B·How Co-Scientist works）。
- 博客把六个角色分成三段：出想法（生成、近似）、辩想法（反思、排序）、改想法（进化、元评审）（B·How Co-Scientist works）。
- 研究目标先被解析成“研究计划配置”：偏好、约束和评判标准（如新颖性、可行性），这些标准贯穿自评、对局和自我改进（N·Methods·From research goal to research plan configuration）。缺省标准五条：贴合目标、合理、新颖、可检验、安全（N·Methods·Overview）。

### 2.2 六个专职角色

| 角色 | 做什么 | 出处 |
|---|---|---|
| 生成 | 检索文献后综合出新方向；模拟专家辩论自我批评；逐层找可检验的中间假定再拼成完整假设；参考元评审反馈与已有假设去找没覆盖的区域 | N·Methods·Generation agent |
| 反思（评审） | 六种评审：不查文献的快速初审；查文献的完整评审；把假设拆成假定逐条核对的深度核验（非根本性错误不直接判死，留给后续改进）；看能否更好解释已有长尾观察；分步模拟找失败场景；根据锦标赛结果调整评审重点 | N·Methods·Reflection agent |
| 排序 | Elo 锦标赛，成对比较；高名次之间用多轮“科学辩论”，低名次单轮比较；新假设起始 Elo 1200；优先让相似的、新的、高名次的上场 | N·Methods·Ranking agent |
| 近似 | 算假设间相似度建近似图，用于聚类、去重，并帮排序安排对局 | N·Methods·Proximity agent；C·How it works |
| 进化 | 六种改法：补文献依据、提升连贯与可行性、受高分假设启发、组合多个高分假设、简化、跳出现有思路；只生成新假设，不改原有的，新假设也要进锦标赛 | N·Methods·Evolution agent |
| 元评审 | 汇总所有评审和对局里的反复问题，生成反馈直接追加到各智能体下一轮提示词（不做微调或强化学习）；生成角色选择性采用以免过拟合；收尾时把前列假设写成研究综述，还能推荐可联系的领域专家 | N·Methods·Meta-review agent、Research overview generation、Research contacts identification |

### 2.3 协作、调度与收敛

- 协作次序：生成出初始假设 → 反思评审 → 排序组织对局；进化、近似、元评审都作用在锦标赛状态上（N·Methods·The specialized agents underpinning Co-Scientist，小结段）。
- 调度：监督定期统计系统状态，包括待评审数量、锦标赛进度、不同产生方式（新生成与进化）的成效，按这些统计给各角色加权采样、分配工作进程（同上，统计段）。状态写进上下文记忆，作为下一轮输入，也便于故障后重启（N·Methods·From research goal to research plan configuration）。
- 收敛：同一份统计用于判断是否到达终止状态（同上）；论文用前十名平均 Elo 与最高 Elo 随计算时间的变化衡量进步，在其实验范围内未见饱和（N·System analysis and evaluation·Scaling test-time compute）。论文没有公开具体的停止阈值。
- 人在回路：科学家可随时改目标、写评审、投入自己的假设参赛，最后从排序结果和综述里挑候选去做实验（N·Methods·Expert-in-the-loop interactions）。
- 工具：网页检索为主，另有专用数据库、私有文献库和 AlphaFold 等专用模型（N·Methods·Tool use；B·Tournament of ideas）。
- 算力去向：博客称大部分计算花在核验假设上（B·Tournament of ideas）。

### 2.4 论文里的消融结论（对我们取舍有用的几条）

- 反思不接检索时，会把已发表的旧想法判成新颖；接检索后新颖性评分明显变准（N·Methods·Ablation analysis）。
- 排序用辩论式提示比简单比较更准，并减少先后顺序偏差（同上）。
- 进化能提升假设质量；元评审能提升正确性评审的准确度（同上）。
- 近似角色的相似度与质量差相关（同上）。

## 三、和 autoloop v3 的异同

| 方面 | Co-Scientist | autoloop v3（加本模块前） |
|---|---|---|
| 目标 | 产出新颖、可检验的假设和研究提案，实验交给人 | 自主跑计算实验，结论要过门禁和独立复现 |
| 调度者 | 监督智能体 + 异步任务队列，按统计加权采样角色 | `auto_driver.py` 监督/执行双模型，按轮次串行，最多 2–3 个 worktree 分支并行 |
| 假设账本 | 上下文记忆中的假设与锦标赛状态 | `hyp_pool.py` 的 `hypotheses.jsonl`，有状态机、依赖、写入范围冲突检测 |
| 排序 | Elo 锦标赛为核心，辩论式对局 | 已有 `pair_rank` 成对 Elo（注释写明借鉴 co-scientist），但没有配对规则、没有评审门槛，排序主要靠优先级分 |
| 评审 | 六种反思评审，完整评审必查文献 | 实验前没有成体系的假设评审；实验后有五道机械门禁与复现关卡 |
| 去重/多样性 | 近似图聚类、去重 | 方向组合 `portfolio_mgr.py` 管方向配额，没有假设级去重 |
| 改进 | 进化角色生成新假设 | 监督手动写后续假设，`negative_followup` 来源 |
| 学习 | 元评审反馈追加到提示词 | `lesson_mgr.py` 经验库，召回后对优先级做有界修正 |
| 检索 | 网页检索、数据库、专用模型 | `search_broker.py` 工单，缺省不联网，联网须批准决定 |
| 收敛 | Elo 趋势与监督统计（阈值未公开） | 边际收益递减停机、转写作门槛 |
| 人在回路 | 改目标、写评审、投假设、终选 | 授权决定、大转向待拍板、转写作等项目负责人拍板 |

相同点：都把科学方法拆成角色循环；都有监督者调度；都用成对 Elo；都让人掌握关键节点。
最大不同：它止于“好假设”，我们落到“可复现的实验结论”；它的计算主要花在辩论与核验假设，我们的主要花在跑实验。

## 四、我们新加了什么（`modules/coscientist`，1.1.0）

1. **构思锦标赛放在实验前**：构思中的假设在池里是 `proposed`，只有 `promote` 交出的才变 `queued`，不占 autoloop 的实验槽位。
2. **反思评审分级落账**：初审、完整、深度核验三级是门槛（不过即 `parked`），观察评审结论为“被否证”也淘汰，模拟、对局复盘只记录；完整评审通过才参赛；深度核验按“根本性假定不成立才判死”。
3. **完整评审强制带检索依据**：照消融结论，新颖性判断必须挂 `search_broker` 工单号或已核文献键，否则拒收。
4. **近似聚类**：标题加声明的词与汉字二元组 Jaccard 建图、分簇、标近重复（近重复不参赛）。这是我们的简化做法，论文没公开相似度算法。
5. **配对规则**：相近优先、新来和高分优先、前 K 名辩论、其余单轮，同一批每条假设最多上场两次；支持记录“交换先后再比一次”。
6. **进化不改父代**：代码里比对父代前后记录，改了就报错；新假设从起始 Elo 重新比。
7. **元评审回灌**：写 `meta_review.md`（给评审必用、给生成与进化选用）和 `overview.md`；可导出能直接交 `lesson_mgr register` 的经验草稿，把反复问题沉淀进经验库。
8. **监督统计与收敛**：`stats --checkpoint` 记录前 N 名均 Elo 与最高 Elo；连续若干检查点涨幅不够先算平台期、建议进化前几名，进化后仍不涨才判收敛；另有假设数、对局总数和每条对局数上限；按“进化与生成谁的均 Elo 高”调两者权重。
9. **交出时保多样性**：每簇最多交一条，须过完整评审。
10. **缺省关闭、零侵入**：不改 autoloop 的任何文件；开关在 `project.json`，关闭时除 `status` 外全部拒绝。已并入 `research` 模块组，新科研项目默认装上但保持关闭。

## 五、没有照搬的部分与原因

- 异步任务队列和多工作进程：我们一次只有一个监督会话，按轮串行足够；并行留给 autoloop 的实验分支。
- 起始 Elo 用 hyp_pool 现有的 1500，不改成论文的 1200：Elo 只看差值，统一起点即可，避免改动 autoloop。
- 研究联系人推荐、专用科学模型（如 AlphaFold）、企业版日志（C·Monitor Co-Scientist runs）：与本模板的使用场景无关。
- 具体提示词（S·Note 9）：本模块不调模型，提示词由监督按规则自写；只把其中可机械检查的约束（轮数上限、结论类别、比较时不看分数）落进代码或 README。

## 六、补充材料逐项对照（S·Note 8 伪代码、S·Note 9 提示词）

| 项 | 补充材料里的做法 | 1.0.0 的做法 | 1.1.0 处理 |
|---|---|---|---|
| 进锦标赛的时机 | 评审完成（完整评审加深度核验）后才由排序加入锦标赛（S·Note 8 ReviewHypothesis、AddToTournament） | 初审通过即可参赛 | 改：完整评审通过才参赛（`tournament.requires_full_review`，缺省开） |
| 主循环停止条件 | 循环条件是想法数未到上限且每条想法的对局数未到上限（S·Note 8 StartCoScientist） | 只有对局总数上限 | 加：每条假设对局上限 `max_matches_per_hyp`；全部赛满算到预算 |
| 分数稳定后做什么 | 分数不再提高时创建进化任务改进前几名（S·Note 8 DecideNextSteps） | 涨幅不足直接判收敛 | 改：涨幅不足先进入平台期并建议进化；平台期内已进化仍不涨才判收敛 |
| 进化取哪些父代 | 取前 5 名（S·Note 8 EvolveTopHypotheses） | 任意父代 | 加：父代须在前 `evolve.parent_top_k`（缺省 5）名内 |
| 配对优先级 | 优先新假设或 Elo 相近者（S·Note 8 RunTournamentBatch）；正文另说相似者优先（N·Methods·Ranking agent） | 文本相近、新、高分 | 加：Elo 相近项 |
| 辩论轮数 | 一般 3–5 轮，最多 10 轮（S·Note 9.3 辩论提示） | 不记录 | 加：`match --turns`，只用于辩论，上限 `max_debate_turns`（缺省 10） |
| 比较时看不看分数 | 比较提示要求忽略各自评审里的分数（S·Note 9.3 比较提示） | 未说明 | 写进 README 与操作规则（不机械检查） |
| 观察评审结论 | 五类结论：已有解释、其他解释更可能、补上缺口、中性、被否证（S·Note 9.2） | 只记录 | 加：`--outcome` 五选一，被否证即淘汰 |
| 起始 Elo | 1200（S·Note 8 AddToTournament） | 1500（沿用 hyp_pool） | 不改：Elo 只看差值，见第五节 |
| 近似度 | 相似度举例为文本嵌入（S·Note 8 UpdateProximityGraph） | 词与汉字二元组 Jaccard | 不改：模板只用标准库；项目可自行换算法 |
| 元评审 | 汇总全部评审与辩论记录，找最常见的弱点与长处，作为全系统反馈；最终综述取前 10 名（S·Note 8 GenerateSystemFeedback、GenerateFinalResearchOverview；S·Note 9.5） | 汇总评审与对局的问题标签；综述取前 `top_n`（缺省 10） | 一致，不改 |
| 生成方式 | 文献检索后生成、模拟辩论生成（S·Note 8 CreateInitialHypotheses；S·Note 9.1） | 由监督生成后写入 | 一致；辩论轮数建议同上写进 README |

阈值标注不变：`parent_top_k=5`、`max_debate_turns=10` 有出处（S·Note 8、S·Note 9.3）；其余阈值仍是起步值，未经实测标定。

## 七、待核

- 资料 C 请求的网址与页内跳转链接不同（`co-scientist-and-alphaevolve` 与 `co-scientist`），抓到的正文是 Co-Scientist 页面，两者是否为同一页的别名未核。
- 模块里的阈值（`pass_mean`、相似度阈值、收敛涨幅等）是起步值，未经实测标定。
