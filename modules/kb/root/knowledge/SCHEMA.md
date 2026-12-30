# 知识库格式

给写条目和记决定的智能体看。动手写之前读；只是查资料不用读，用 `kb.py query` 就行。

## 条目（`entries/**/*.md`）

一条一个文件，文件名等于 id。开头是 `---` 包起来的一个 JSON 对象，后面是 Markdown 正文。

```text
---
{
  "id": "fact-free-shipping",
  "title": "满 99 元包邮，偏远地区除外",
  "kind": "fact",
  "status": "confirmed",
  "scope": ["示例网店", "优惠"],
  "aliases": ["包邮门槛", "运费"],
  "tags": [],
  "updated": "2025-05-01",
  "decisions": ["d-20250501-093000-pricing-shipping"],
  "sources": [{"path": "docs/SPEC.md", "heading": "优惠", "quote": "满 99 元包邮，偏远地区除外。", "evidence": "user_decision"}],
  "relations": [{"type": "supersedes", "target": "fact-old-shipping", "reason": "门槛从 59 元改成 99 元"}]
}
---
# 结论
订单满 99 元包邮；偏远地区照收运费。

# 历史变更
原来是满 59 元，后来改成 99 元。
```

### 必填字段

- `id`：全库唯一，小写英文、数字、短横线。定了不改。
- `title`：写现行值。检索最看重标题，所以值变了要改标题，不要只在正文里加批注。
- `kind`：`fact` 事实、`module` 模块说明、`procedure` 做法、`incident` 事故、`rationale` 理由、`snapshot` 某一刻的状态、`gap` 还不知道的事、`hypothesis` 猜想、`experiment` 实验。
- `status`：`confirmed` 有出处支持、`planned` 计划中、`unresolved` 未定、`historical` 只有历史价值、`superseded` 已被替代、`snapshot` 快照。`confirmed` 只表示出处这么写，不等于已实现或已上线。
- `scope`：适用范围，至少一个。`aliases`：别人会怎么叫它，查询时别名逐字命中会直接进结果，值得认真填。`tags` 可空。
- `updated`：上次核对的日期。
- `sources`：至少一条。`path` 用相对项目根的路径（也接受绝对路径）；`quote` 必须是原文里真实存在的一小段，校验时会回原文核对；`evidence` 取 `user_decision / specification / documentation / code / observation`。
- `relations`：`{type, target, reason}`，`reason` 必填，它会原样显示在检索结果里。类型：`constrains` 约束、`depends_on` 依赖、`implements` 实现、`diagnosed_by` 根因见、`explains` 解释、`supports` 佐证、`refutes` 反驳、`related_to` 相关、`part_of` 属于、`supersedes` 替代。

### 可选字段

- `decisions`：依据哪些决定，写决定 id。证据类型是 `user_decision` 时必填。
- `durability`：`temporary` 一时的状态，`stable` 长期成立。一时的必须带 `expires_at`，到期后缺省不再出现在检索里。一时的不能替代一直的。
- `expires_at` / `valid_until` / `valid_from` / `observed_at`：带时区的 ISO 时间。`snapshot` 必须有 `observed_at` 和 `expires_at`。
- `review_by`：`gap`、`planned`、`unresolved` 的复核日，不填按 `updated` 加 14 天。
- `partially_superseded_by`：`[{target, what}]`，写在旧条目上，表示只有一部分被新条目覆盖。
- `code_refs`：`[{path, symbol, reason}]`，这条知识落在哪段代码。
- `generations`：项目在 `kb-config.json` 里配了代际时才必填。

### 正文

按需写这几节：结论、为什么、适用与例外、历史变更。第一行非标题文字会当作一行摘要显示在检索结果里，所以结论的第一句要能独立看懂。事故条目必须有四节：现象、根因、修法、怎么防。不知道原因就写“来源未说明”，不补推测。一条尽量不超过 3 KB，超了拆开。

### 写的时候程序会查什么

报错（不改就建不了索引）：
- 摘录在原文里找不到；关系指向不存在的条目；替代关系成环。
- 证据写用户决定却没挂决定 id。
- 把决定写成条目（`kind=decision`）。决定只用 `kb.py decide` 记。
- 一时的事实没带失效时间；一时的去替代一直的。
- 正文开头加“已过时”“已被某某覆盖”这类批注而不改状态和标题。

警告（先提醒，项目可在 `kb-config.json` 的 `strict` 里升级成报错）：
- 标题或结论里有“目前、暂时、本周、在途”这类词，却没带失效时间或复核日。
- 标题或结论里有“总是、一律、每次、从不”这类词，而摘录里没有。防止把一次观察写成普遍规则。
- 事故条目缺小节。

## 决定（`decisions/`）

只用工具写，不手改文件：

```
kb.py decide --topic <话题> --title "<一句话>" --authority user --quote "<修订错字后的原话>" [--statement "<书面理解>"] [--values "<数和范围>"] [--summary "<补充或过渡校正记录>"] [--entries <条目id>]
kb.py withdraw <id> --reason "<原因>" --authority user --quote "<原话>"
```

- 用户的决定必须带原话；别人的决定必须写依据（`--basis`）。时间由工具盖。`statement`（记录者的书面理解，保留合理推断）和 `values`（涉及的数和适用范围）可选。
- **语音原文两版**：语音转写文本分两层——**原始转写**只读，不进索引和召回；**修订错字版**（套用易错词表，只改错字、保留口语原意）是真值，供索引、召回和模型使用。记决定时，“原话”存两版：修订版主用，原始转写附带；打字输入、无错字的，原始版可以为空。
- **过渡做法**（`kb.py` 尚未支持两版原话字段前）：`--quote` 先填修订错字后的原话，同时在 `--summary` 里写 `语音校正：X=Y`（无错字可省），标明改过的词对便于溯源；待 `kb.py` 支持两版字段后改用独立字段。
- 同一话题已有现行决定时，必须逐条声明：`--supersedes <id>` 覆盖、`--partly <id>:<哪部分>` 部分覆盖、`--coexists <id>:<理由>` 并存。不声明工具会拒绝，并列出那几条。
- 新话题加 `--new-topic "<话题标题>"`。临时决定加 `--expires <时间>`。
- 现行一览 `decisions/CURRENT.md` 一行一条、不带原话；原话和沿革在 `views/decisions/<话题>.md`，或 `kb.py show <id>`；版本链在 `views/index/by-decision.md`。都是脚本生成的。

## 易错词表（`voice-glossary.json`）

每个项目可按需自建 `knowledge/voice-glossary.json`（不随模板预置空文件），用于修订语音转写错字与沉淀误改反例。

- **为什么放这里**：紧挨 `kb-config.json` 放在 `knowledge/` 根下，因为词表直接服务于决定修订、条目写入和检索防污染；采用 JSON 与 `kb-config.json`、`eval/queries.json` 一致，只用标准库便于后续脚本读取；不在 `guard.protect_paths` 内便于维护，也不在 `doc_dirs` 内，不会把错字污染进索引。
- **格式**：

```json
{
  "replace": {
    "APY": "agy",
    "Gimini": "Gemini",
    "原画": "原话"
  },
  "anti_examples": [
    {"raw": "原词", "not": "误改词", "reason": "不自动改的原因"}
  ]
}
```

- **使用与维护**：修订语音转写时套用 `replace`、避开 `anti_examples`。同一无歧义错字出现 ≥2 次、或属项目专有名词/常用工具名时补进 `replace`（有上下文歧义的不进）。用户指出纠错不对时，若 `replace` 里有该项先移除，再把原词、误改词和原因追加进 `anti_examples`。多线并行时由总协调或知识库线维护；单线项目改前先读最新文件。

## 检索结果怎么读

每条开头的方括号是 `[现行性 | 类型 | 日期]`。第一格不是“现行”的，不能当现行值引用，按它指的新条目去读。被覆盖、撤回、过期的缺省不出现，结果末尾会提示有几条没显示，加 `--history` 才出。“关联”一节是沿关系带出来的，字面未必相关，每条标了从哪条、经什么关系来的。没有结果时会明说“未命中”：这是知识缺口，去问，不要猜。

## 索引与生成物

- **原件是唯一真值**：`entries/`、`decisions/`、`agi-decisions/` 里的文件是唯一真值。
- **索引只是缓存**：`generated/`（含 `index.sqlite`）、`views/`、`decisions/CURRENT.md` 都是脚本生成的缓存与生成物，不手改，随时可以丢弃并运行 `kb.py build` 重建。

## 猜想与实验（`hypothesis` / `experiment`）

自主研究里的可证伪假设用 `kind: "hypothesis"`，验证它的实验用 `kind: "experiment"`；推翻某条猜想或结论的关系用 `refutes`。

`hypothesis` 条目必须写 `hypothesis_status` 字段，并与 `status` 严格按下面映射填写（`kb.py validate` 会核对，不符报错）：

| `hypothesis_status` | 对应 `status` | 含义 |
|---|---|---|
| `待验证` | `unresolved` | 刚提出，尚未做实验验证 |
| `初步支持` | `planned` | 单轮或单一设置支持，待独立变体复核 |
| `成立` | `confirmed` | 经独立变体复核后成立 |
| `被否定` | `historical` | 被对照实验反驳（可用 `refutes` 连向实验） |

## agi 决策（`agi-decisions/`）

智能体自主做出的决策单独存在 `knowledge/agi-decisions/<年>/<月>/agi-d-YYYYMMDD-HHMMSS-<slug>.md`，与用户/总协调决定（`d-...`）分开，只经 `kb.py` 读写：

```
kb.py agi-decide --from-json <decision.json> [--dry-run]
kb.py agi-update <id> --outcome "..." [--status 已执行|已核验|撤回|被推翻] [--evidence ...]
kb.py agi-query [--role ...] [--model ...] [--run-id ...] [--round ...] [--status ...] [--topic ...] [--since ...] [--until ...] [关键词]
kb.py agi-show <id>
```

- **必填 JSON 字段**：`id`、`recorded_at`（工具盖 UTC 时间）、`title`、`topic`、`agent{role, model, run_id, round}`、`project_scope`、`trigger`、`inputs[{path, quote}]`（`agi-decide` 落盘前预检纯文件路径与原文摘录，路径不带 `:行号` 后缀）、`options[{plan, pros, cons}]`、`chosen`、`rationale`、`criteria`、`authority{basis, user_decisions[d-...]}`、`reversible`、`status`、`outcome[]`、`status_history[]`、`links{entries, experiments, supersedes}`、`superseded_by[]`。
- **状态与流转**：`提议` → `{已执行, 撤回, 被推翻}`；`已执行` → `{已核验, 撤回, 被推翻}`；`已核验` → `{被推翻}`；`撤回`、`被推翻` 为终态。`agi-update` 绝不修改原有字段，只追加 `outcome` 和状态变更记录并盖时间。
- **校验降噪与跨库授权**（`knowledge/kb-config.json` 可选配置）：
  - 终态记录（`撤回`/`被推翻`）的历史摘录漂移或历史截断尾连字符降级为 `[终态历史]` 警告，不阻断全量 `kb.py build`（结构完整性与推翻环仍报错误）；
  - 配置 `"living_docs": ["auto/结论汇总.md", ...]`（或在 `inputs[]` 带 `"snapshot_sha256"`）时，已核验记录引用的活文档演进降级为 `[活文档已演进]` 警告；仍推荐优先锚定定稿/只追加文件；
  - 配置 `"external_decision_roots": ["<只读外部知识库 knowledge 目录>"]` 时，`agi-decide` 与 `validate` 只读合并外部 `decisions/` 中的 `d-...` 编号校验 `authority.user_decisions`（绝不写入外部目录，并避开禁区）。
- **检索与视图**：`kb.py build` 后进统一检索（`kb.py query` 结果标明 `agi 决策`，`被推翻`/`撤回` 缺省隐藏、`--history` 可见），并在 `views/agi-decisions/` 生成 `by-round.md` 和 `by-agent.md`；`kb.py render` 图谱里可见它与条目、实验的关联。
