# 科研走查与运行中换路

只用合成记录，把研究问题、方法、证据和运行中的下一步放在一起核对。没有联网、真实论文检索、正式预注册、工单派发、盲集调用、实物实验或发布。分支回执为预置的合成观测，不能据此报告科研发现。

## 复跑

在本目录执行以下命令。依赖同级目录 `../methods/methods.json` 的方法编号及来源类型。demo.py 只打印一个 JSON 对象。第二条命令在内存中复算两次，核查结果一致性和研究分支条件。

```text
python -I -B -X utf8 demo.py
python -I -B -X utf8 test_study.py
```

从本目录导入后可以查看一个完整案例。

```python
import demo
record, host = demo.runtime_fixture("plateau")
case = demo.evaluate(record, host)
assert case["decision"]["action"] == "switch"
assert case["next_round"]["executable"] is False
```

## 运行中遇阻怎么办

以重复状态压缩为例。把 AABBA 改成 ABA，变化次数仍为两次，减少的两条记录却可能是读者估计等待时间的依据。保留计数不等于保留含义。

1. **R07 或 R08 → R19**。从运行监控或结果核查接收信号。例子覆盖连续三轮未达标、结果矛盾、意外好或坏、噪声、样本不足、成本失衡和外部基线变化。触发阈值属于示例，不是通用标准。这里核对带引用的单个事件，不自行推断真实趋势。权限撤回、异常漂移和超预算先停受影响的工作，留待核点。
2. **R20 → R21**。暂停原尝试，分别问测量、实现、前提、方法和目标边界哪里可能出错。按原研究、失败记录、相邻方法三个方向查合成来源，对照原文和撤回标记，分开记录已知、局限、未知。材料不足不认定首创。
3. **R22 → R23**。预算允许且原文可核时，提出两支可并行的小检查。一支复放原记录，排查评分或实现错误。另一支保留连续长度，区分方法缺陷和需求遗漏。逐项检查分支、信号、原目标、方案指纹、基线、指标、独立复核人和证据引用。每支预留一个合成预算单位，实际未启动代理。失配或重复证据不能算已验证。
4. **R24 → R12**。写回判断依据。保留路线、改换方法或另立比较版本时回 R02 形成建议。原目标与基线不被覆盖，指标变化、基线推进都需另起版本，不能当作突破。证据不足或没有两支检查的预算时保留未知，转 R14 核对账目。若连原定结果也未记齐，则退 R12 补证。

| 查看 cases 中的 name | 复核重点 | 结果 |
| --- | --- | --- |
| plateau、contradiction | 原方法重现信息损失，保留长度的对照给出不同解释 | switch，建议下轮试验 |
| unexpected_good、unexpected_bad | 反证发现语境缺失或实现问题 | retain，先修复再验证 |
| metric_changed、baseline_advanced | 不再具备同口径可比性 | rebaseline，另立版本 |
| noise、insufficient_data、cost_imbalance | 两支没有区分出解释 | unknown，保留未解项 |
| unreliable_material、no_budget | 关键原文不可核或预算耗尽 | 不启动分支，归档未知 |

planned 仅表示下一轮建议。示例总预算为六个合成单位，已使用四个，检查两支后 decision.remaining 为零。此时 next_round.requires_new_budget 为 true，executable 为 false。任何建议都不自动续费、不追加授权、不启动下一轮。

## 常规研究与证据闭合

- R15 同时检查既有工作和失败记录。未回原文就在 R15 留缺项，来源撤回后停止采信。R16 用失败、信号和应对三栏作轻量预演，不额外要求独立演练。R17 再看竞争解释、混杂、漂移、数据或前提可得性和预算。
- R05 根据问题选方法。theory 为 M02，核对局部删除论证和边界条件。qualitative 为 M09，保留两种阅读目的和反例。mixed 组合 M06、M09 和 M10，同时看计数、编码及冲突。理论与质性不要求盲测集，只有本例的混合方案需要 R18 小试。这里没有形式化证明器或真实访谈分析。
- R06 在执行前记录规则和全部预期结果。R07 监控，R13 独立检视和反证，R08 依原规则判读，R09 交回，R14 逐项核账。缺少零结果、同一项重复、漏报失败或凭证失配都回 R12。已列明的失败与偏离保留在原轮，结论不确定，另给新方案建议。
- missing_zero 与 restored_zero 演示同一冻结方案下查回遗漏的零结果。补证只恢复原有同一份收据。先前失败记录不会被修改。

## 数据边界

顶层字段为 cases、counts、fields、ok、synthetic、registered、published。每例保留 project、target、task、round、version、sources、risks、alternatives、methods、plan、monitor、checks、outcomes、deviations、pending、evidence、signals、diagnosis、search、branches、baseline、metric、decision。trace 是本例实际经过的判断节点。status 和 reason 表示当前状态与原因。archived 只代表该示例预期结果已核齐，不保证真实科学结论成立。

fixture 和 runtime_fixture 同时生成研究记录及独立副本 host，用来模拟事先封存的方案、合成原文、作者、监测和检视结果。两份数据在同一进程可修改，摘要只用来识别演示中的改动。真实应用需另行核验身份、原始资料、时钟、独立性、预算和持久存储。

已核的预试失败或异常漂移暂停相应执行，保留现场，按 B25 进入 R19，交 R20 诊断，未自动重试。两支证据若共用同一引用，均记作未核实，换口径也不能抵销该缺口。
