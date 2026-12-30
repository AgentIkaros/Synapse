# V9 科研流程的公开依据与取舍

这份表区分原文、模板建议和权限边界。读表时先看节点，再查对应来源的具体位置。机器可读版见 [sources.json](sources.json)，其中 source 是原文要点，use 是本模板的取舍，limit 写明适用边界。文献与指南没有授予实际操作权限。

## 工程硬边界

- 先核危害、伦理、数据与动作权限。缺失时暂停受限步骤，保留可独立进行的安全查证。不得因卡点绕过权限，也不得把任务内容或私有样本发给外部检索服务。
- 本地事前记录、独立复核或内部入档都不构成外部注册、联系作者、上传、发表或发布许可。真实操作需要另行授权。
- 记录已见信息，不回填原计划。不能用改过的判据给旧结果追认通过，不能把缺证算成零效应、同数据复算算成新样本重复，或把未检到可靠资料说成首创。
- 归档遵守许可范围和保留期。缺权限的原件只留获准的来源标识、核验层级和缺项，不复制受限内容。

## 运行中遇阻，按问题回查

| 节点 | 要回答的问题 | 留下什么 | 依据 |
|---|---|---|---|
| R19 触发 | 哪项预期落空，异常是否足以改变判断？ | 原判据、实测差、时间、版本和触发信号 | S05、S13、S14 |
| R20 分诊 | 操作是否获准，输入、量具、环境、实现、预算或假设哪项有变化？ | 已排除项、仍可能的原因、受限步及责任人 | S13–S15 |
| R21 追溯 | 原论文实际测了什么，有没有负结果、勘误或相反解释？邻域方法需要哪些共同条件？ | 查询范围、原文定位、异议、迁移前提与证据空白。找不到可靠来源就记未核 | S01、S02、S11、S12、S16 |
| R22 区分 | 哪个可观察结果能使竞争解释给出不同预测？ | 预先列出预测、最小有效检查、资源上限、停止条件和无法区分时的去向 | S04、S06、S15 |
| R23 复核 | 修正后还能用原输入、版本记录、指标与预算复验吗？ | 前后差异、实际成本、不确定性及不可比项。独立新样本另列 | S07、S09、S10、S14 |
| R24 取舍 | 证据支持继续、改方向，还是不足以下判断？ | 继续的依据，或新假设及重新核准的范围；未知时保留缺项和重查触发条件 | S14–S16 |

这条路径是工作流建议。检索要针对尚未排除的解释。已有证据可直接分辨时，不为填表重复检索。没有获准且有效的下一步时，保留限制和未决项。

## 来源与节点

“建议”适用于相符的问题；“可选”只在相应研究设计或证据类型下选用。两者都不把领域指南升级为跨项目强制标准。除 S12 只核作者摘要外，其余均核对了所列原文段落。在线手册可能修订，后续引用应按章节和标题复核。

| 来源与位置 | 节点及取舍 | 原文要点 | 对流程的影响 | 边界 |
|---|---|---|---|---|
| S01 [ICMJE · Preparing a Manuscript for Submission to a Medical Journal](https://www.icmje.org/recommendations/browse/manuscript-preparation/preparing-for-submission.html) · g. References → i. General Considerations | 建议 · R15、R12、R21 | 尽量引用原始研究，检查引文能否支持主张，留意撤稿。 | 把综述当作检索入口。对关键断言回查原论文的方法、结果和表图，记录版本、更正或撤稿状态。 | 医学稿件指南。只有摘要时标明核验层级，不把摘要扩写成全文结论。 |
| S02 [Cochrane Handbook · Chapter 4: Searching for and selecting studies](https://www.cochrane.org/authors/handbooks-and-manuals/handbook/current/chapter-04) · Key Points、§§4.5、4.6.1–4.6.4 | 建议 · R15、R18、R14、R21 | 记录检索过程，取得候选全文并识别同一研究的不同报告；可先试用筛选标准。 | 保存检索库、检索式、日期和纳排理由。把同研究的多份报告串联，按研究计数，试筛有分歧的材料。 运行中遇阻时换同义词和主题词，再按相似机制查邻域方法。 | 适用于证据综合。一般查证不宣称做完了系统综述，检索不到也不等于研究不存在。 邻域迁移需另验前提。 |
| S03 [NASA GSFC-HDBK-8004 · Guideline for Failure Modes and Effects Analysis and Risk Assessment](https://standards.nasa.gov/sites/default/files/standards/GSFC/Baseline/0/GSFC-HDBK-8004_Approved_1.pdf) · §4.1 General，正文第 12 页 | 可选 · R16、R07 | 工程失效模式分析追踪单项失效的原因、影响、可能性、探测和缓解，随设计与测试更新。 | 预演时先假定目标落空，倒推原因。若能识别具体部件或流程，再列失效模式、信号、后果和缓解动作，并在运行中更新。 | 倒推问题是本模板的提问方式。FMECA 是结构化工程分析；只列担忧不能称完成 FMECA，也不代表 NASA 认证。 |
| S04 [STROBE Statement · Combined checklist for observational studies](https://www.strobe-statement.org/fileadmin/Strobe/uploads/checklists/STROBE_checklist_v4_combined.pdf) · 合并表第 7、9、12、16、19、20 项，PDF 第 1–2 页 | 建议 · R17、R05、R13、R08、R22 | 报告潜在混杂、偏差来源、调整方法、估计精度和解释的局限。 | 先列竞争解释和可区分它们的证据。观察研究对照调整前后结果，检查偏差方向与敏感性，限制因果措辞。 | 它是观察性流行病学报告清单。列出或调整混杂因素无法单独证明因果识别成立。 |
| S05 [NIST/SEMATECH · What are the steps of DOE?](https://www.itl.nist.gov/div898/handbook/pri/section1/pri14.htm) · §5.1.4，实际注意事项及序贯或迭代段 | 建议 · R17、R18、R07、R14、R19 | 先检查量具与试验可行性，留应变余量，观察漂移并记录变更；可以分小步试验。 | 列资源、依赖和可完成的验证范围。先小规模跑通测量与记录流程，运行中核漂移、资源消耗和非计划变更。 | 面向受控工程实验。预试只能确认已检查的环节，不能据此宣称主假设成立；原始记录依权限和保留期管理。 |
| S06 [NIST/SEMATECH · Mirror-Image foldover designs](https://www.itl.nist.gov/div898/handbook/pri/section3/pri3381.htm) · §5.3.3.8.1，首段及分辨率 III 到 IV 的示例 | 可选 · R05、R12、R13、R22 | 对适宜的分数因子设计，镜像折叠可分离主效应与二因素交互的混杂。 | 先列别名关系。若目标效应仍混杂，补相反符号的设计点或另做确认；补完重核可估计的效应。 | 限定在适用设计，不能保证所有交互都可分离。无法补组时明确哪些效应无法归因。 |
| S07 [Center for Open Science · Preregistration](https://www.cos.io/initiatives/prereg) · Transparent Changes；FAQ 关于探索与确认及已开始研究的调整 | 建议 · R06、R07、R08、R14、R23 | 区分预定与探索性分析，透明披露计划的变化与未报告的原定分析。 | 在看到目标结果前记明假设、方法、判据和退出规则。保留原版，新增偏离时间、当时已见信息、原因及影响。 | 本地事前记录不等于正式预注册。已见数据须标明；事后发现保留探索身份，重新确认另取适当证据。 |
| S08 [Cochrane Handbook · Chapter 5: Collecting data](https://www.cochrane.org/authors/handbooks-and-manuals/handbook/current/chapter-05) · §5.2.1 与 §5.4 Step 4，数据提取表试用 | 可选 · R18、R15、R12 | 建议在正式提取前试用数据表，并与来源核对提取结果和字段。 | 用少量获准报告试填，核对字段定义、缺漏和原文位置。若规则变更，注明旧记录哪些需要重查。 | 面向综述数据提取。小样本试填不证明覆盖完整，也不能替代相应领域的独立核对。 |
| S09 [NIST Technical Note 1297 · Reporting Uncertainty](https://www.nist.gov/pml/nist-technical-note-1297/nist-tn-1297-7-reporting-uncertainty) · §§7.1–7.3 | 建议 · R05、R07、R08、R12、R23 | 说明不确定度分量和评定方式；给出扩展不确定度时说明覆盖因子，并说明概率解释的依据。 | 测量任务记录单位、误差来源和合成方法。按事前判据判断不确定度是否影响结论，跨界且无明确规则时补证或保留未决。 | 只适用于量值测量。跨界处理是本模板的保守建议；覆盖因子不能脱离假设直接换成固定置信水平。 |
| S10 [National Academies · Reproducibility and Replicability in Science](https://www.nationalacademies.org/read/25303/chapter/3) · Summary → Definitions，2019 年 | 建议 · R13、R08、R12、R23 | 区分同数据、同计算条件的复算和使用自有新数据检验同一科学问题的重复研究。 | 分别记录输入、代码、环境与差异，另标是否使用独立新数据。指定能推翻结论的检查，分开报告通过项与未验项。 | 术语沿用该报告。换执行者不自动产生新数据；一次差异需要解释，不直接判定理论为假。 |
| S11 [Cochrane Handbook · Chapter 13: Assessing risk of bias due to missing evidence in a meta-analysis](https://www.cochrane.org/authors/handbooks-and-manuals/handbook/current/chapter-13) · Key Points 与 §13.1 Introduction | 建议 · R08、R12、R14、R21 | 结果的方向、大小或显著性影响报告选择，会使综合证据出现偏差。 | 逐项对照原计划，保留零结果、反向结果、失败运行和缺失理由。区分结果接近零、精度不足和根本没有结果。 | 针对证据综合的缺报风险。内部完整入档不要求公开原数据；未报告不能按零效应填补。 |
| S12 [Tong、Sainsbury、Craig · COREQ: a 32-item checklist for interviews and focus groups](https://pubmed.ncbi.nlm.nih.gov/17872937/) · 作者摘要 Methods 与 Results，PMID 17872937，DOI 10.1093/intqhc/mzm042 | 可选 · R05、R13、R14、R21 | 作者摘要涉及研究者反思、抽样与情境、记录方式、主题形成和参与者核对。 | 访谈或焦点小组保留取样理由、研究者立场和主题推导路径。用相反材料检查解释，说明是否有条件进行参与者核对。 | 仅核作者摘要，未核全文清单。相反材料检查是模板建议；不能据此要求联系参与者、公开引文或给所有定性研究打分。 |
| S13 [NIST/SEMATECH · Are the model residuals well-behaved?](https://www.itl.nist.gov/div898/handbook/pri/section2/pri24.htm) · §5.2.4，残差假设与偏离 | 可选 · R19、R20 | 检查残差是否随时间、预测量或因素设置呈现未解释结构。 | 若残差持续呈现结构，记录触发图样、输入和版本，先查漂移、异常点来源与假设，再决定是否重建模型。 | 限符合相应假设的拟合任务。图样是诊断线索，不能据此直接删点或锁定原因。 |
| S14 [NIST/SEMATECH · How to confirm DOE results (confirmatory runs)](https://www.itl.nist.gov/div898/handbook/pri/section4/pri46.htm) · §5.4.6，原环境复现与异常检查清单 | 建议 · R19、R20、R23、R24 | 确认运行尽量重现初始环境；意外结果应核环境变化、设置、模型和预测值。 | 先分开记录条件变化、实现错误和解释冲突。修正后按原口径重跑，列预期、实测与未解释差异；必要时另立后续试验。 | 工程确认不等于独立新数据复制。更换指标或目标后只能另列结果，不能混算增益。 |
| S15 [NASA Systems Engineering Handbook, Rev. 2](https://science.nasa.gov/wp-content/uploads/2023/04/nasa_systems_engineering_handbook_0.pdf) · §6.8.1.2 Process Activities，PDF 第 177–180 页 | 建议 · R17、R20、R22、R24 | 比较候选方案时纳入成本、风险和约束，检查不确定性是否足以改变排序。 | 给竞争解释各写一条不同预测，优先做能改变判断且获准、可负担的最小检查。先约定结果对应的去向，不能区分就保留未知。 | 最小区分试验是模板推导。决策分析本身不证明因果，资源不足也不能简化掉必要的有效性检查。 |
| S16 [Cochrane Handbook · Chapter 15: Interpreting results and drawing conclusions](https://www.cochrane.org/authors/handbooks-and-manuals/handbook/current/chapter-15) · §15.3.2，P 值与统计显著性 | 建议 · R08、R21、R24 | 不能把较大的 P 值直接解释为干预毫无效果，需结合区间和效应大小。 | 查阴性结果时核精度和可排除的效应范围。证据不足就记录未知、可区分所欠证据及下次触发条件。 | 只讨论相应统计推断。资料空白无法证明无效或首创；定性研究与证明不套用 P 值规则。 |
