# 节点工单索引

母版 0.4.5 · 架构 V9.1 · AgentIkaros。节点旁的短标签说明用途。开放步骤仅为准备本轮材料，主机授权和独审另行核实。下表与两张图均由 bindings.json 生成。

| 节点与工作 | 可用岗位 | 必需操作 | 可选操作 |
|---|---|---|---|
| E01 机主提愿望 | 不派单 | 人工 | 无 |
| E02 回读意图与拆步 | P0 | plain | read |
| E03 本步获准？ | 不派单 | 核权 | 无 |
| E04 并行派工 | P0 | split | read、plan-paper |
| E05 正式接口 | P1 | design | read |
| E06 逐支对得上？ | P1、P5、P6 | design | read |
| E07 独审通过？ | P7 | verify | read、fields |
| E08 总控记账 | P0 | plain | read |
| E09 总控归集 | P0 | plain | read |
| E11 停受限步骤 | 不派单 | 停步 | 无 |
| E12 原单已成？ | P0 | plain | read |
| E13 停写待核 | 不派单 | 停步 | 无 |
| E14 只读看板 | 不派单 | 旁路 | 无 |
| E15 允许发布？ | 不派单 | 核权 | 无 |
| E16 交给发布岗 | 不派单 | 发布岗 | 无 |
| E17 保留候选 | 不派单 | 停步 | 无 |
| E18 许可与政策 | 不派单 | 核权 | 无 |
| E19 总控归集 | P0 | plain | read |
| E20 复述与澄清 | P0 | plain | read |
| E21 机主答复 | 不派单 | 人工 | 无 |
| E22 合入并复测 | P5、P6 | plain | read、fields |
| E23 调研与文书 | P3、P4、P5、P6 | plain | paper、atlas、read、transfer |
| E24 美术与交互 | P2 | plain | atlas、read |
| E25 前后端替身 | P3、P4 | plain | read |
| E26 测试与集成 | P5、P6 | plain | fields、read |
| E27 恢复原任务 | P0、P1、P2、P3、P4、P5、P6 | transfer | read |
| R01 接研究问题 | P0 | plain | read |
| R02 界定待解问题 | P1 | protocol | read |
| R03 本步合规？ | 不派单 | 核权 | 无 |
| R04 可干预？ | P1 | protocol | read |
| R05 组合研究方法 | P1 | protocol | read |
| R06 锁定方案 | P1 | protocol | read |
| R07 执行与监测 | P5、P6 | monitor | read |
| R08 足以判读？ | P1、P6 | protocol | read |
| R09 记录结果 | P5、P6 | protocol | read、note、transfer |
| R10 暂停受限项 | 不派单 | 停步 | 无 |
| R11 非干预方法 | P1 | protocol | read |
| R12 继续探索？ | P0 | plain | read |
| R13 独立反证与复核 | P7 | verify | read、fields |
| R14 核全再归档 | P0 | protocol | read、transfer |
| R15 检索与核原文 | P1、P6 | protocol | read |
| R16 预演失败 | P1 | protocol | read |
| R17 核可行性 | P1 | protocol | read |
| R18 按需做最小预试 | P5、P6 | monitor | read |
| R19 识别瓶颈 | P5、P6 | monitor | read |
| R20 按证据分诊 | P1 | protocol | read |
| R21 主动拓展检索 | P1、P6 | protocol | read |
| R22 并行判别小试 | P5、P6 | monitor | read |
| R23 同口径复核 | P5、P6 | monitor | read |
| R24 写回探索记录 | P5、P6 | protocol | read、note、transfer |

## 对应指引

| 操作 | 技能 | 工具或参考 | 何时使用 |
|---|---|---|---|
| read | kb-read | 无 | 仅在需要核对项目依据时读取现行条目，引用来源和范围。 |
| note | kb-note | 无 | 项目已明确委托记录，保留来源、适用范围和替代关系。 |
| transfer | handover | 无 | 核同任务的写入人、现行证据、未完成项与接手条件。 |
| split | dispatch | order-check | 拟单并按批检查字段和冲突，不实际派送。 |
| fields | 无 | order-check | 仅检查脱敏草案，不能据此决定派送。 |
| plan-paper | paper-writing-pipeline | 无 | 将写作和复现、复核分别指派。 |
| paper | academic-paper-draft | 无 | 按确认的证据范围起草指定段落。 |
| atlas | 无 | atlas | 展示调研关系，须使用统一版图义和来源清单。 |
| design | 无 | interfaces | 核对输入、输出、依赖和待确认项，未获准只交方案。 |
| monitor | 无 | method | 核对方法、对照、成本和停止规则，按原口径登记异常。 |
| verify | 无 | method | 独立复核同版证据，列反例和未验项，不批准发布。 |
| protocol | 无 | method | 沿研究契约核对来源、方法、前提和未知范围。 |
| plain | 无 | 无 | 本步按工单返回所需结果，不额外加载专项卡。 |

缺少本步能力时只回缺项，由原总控核实可用宿主或拆出不依赖该项的工单。不得降级成整套技能。无技能的任务仍遵守原项目规则。
