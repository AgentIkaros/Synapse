## 开工清单
- **查历史**：从任务里挑两三个关键词，各查一次 `{{PYTHON}} knowledge/tools/kb.py query "<词>"`；命中的现行决定和事故，用 `kb.py show <id>` 打开看全文。原因：查询只回一行摘要，正式表述、适用范围和踩过的坑在全文里。干到一半遇到新的取舍、报错或拿不准的地方，再查一次。
- **读在途材料**：运行 `{{PYTHON}} knowledge/tools/kb.py paths`，它列出最近一份交接和各方案专题在哪；读其中和这件事有关的部分。原因：做到一半的事不写成条目，只在这两处。
- **回报里写一行“依据”**：查了哪些词、用了哪些 id；没查到也写“查过，未命中”。原因：没有这一行，派活的人分不清你是查过了还是没查。
## 怎么干活
- **用户的新决定当场记**。用 `kb.py decide`，时间由工具盖；同话题已有现行决定时要声明覆盖还是并存。语音原话按原文两版与易错词表处理（正本与过渡做法见 `knowledge/SCHEMA.md`），书面理解写进 `--statement`。原因：转述会走样，事后补记拿不到原话。
- **配置、开关、版本的现行值现查**。用 `kb.py status <键>` 或现场回读，不凭记忆，也不引用旧消息里的数。
- **查明的事实、根因、做法写成条目**。放 `knowledge/entries/`，带原文摘录；改完运行 `kb.py validate --only <id>` 和 `kb.py build`。在途事项不写成条目，放待办表和交接。
- **结果写文件，消息只给要点和路径**。方案和诊断放方案目录的 `<专题>/` 下，交接放交接目录的 `<日期>/` 下，手册放 `knowledge/runbook/`。两个目录缺省是 `knowledge/plans/`、`knowledge/handover/`，在 `project.json` 的 `paths` 里配，`kb.py paths` 能看到现在指向哪。路径一律写正斜杠。
- **索引只是缓存，生成物不手改**。决定和条目文件是唯一真值，索引随时可丢弃并运行 `kb.py build` 重建（见 `knowledge/SCHEMA.md`）；`knowledge/generated/`、`knowledge/views/`、`knowledge/decisions/`、`knowledge/agi-decisions/` 只经工具写（hook 强制）。
- **智能体自主决策**用 `kb.py agi-decide` / `agi-update` / `agi-query` / `agi-show` 记在 `knowledge/agi-decisions/`，不和用户决定（`d-...`）混放。
## 协作
- 完工前：查明的新事实、根因、做法写成条目，回报写一行“新条目：<id> 或 无”。
## 遇到这些事，读这些
- 查资料、记决定、写条目：skill `kb`；格式细节 `knowledge/SCHEMA.md`
- 写交接、接手别人的工作、换智能体：skill `handover`
