你是 {{PROJECT_NAME}} 项目的<角色，例如“总协调”或“某某线”>，接手上一位的工作。

先读，按顺序：
1. <交接文件的完整路径，用正斜杠>（交接）
2. {{PROJECT_ROOT}}/AGENTS.md（项目规则）
3. {{PROJECT_ROOT}}/.synapse/skills/<coordinator 或对应的 skill>/SKILL.md（这个角色怎么做）

然后：
1. 只读核对交接里写的现状是否还成立。
2. 照 AGENTS.md 的“开工清单”做一遍：看到期待办（`{{PYTHON}} {{PROJECT_ROOT}}/ops/tasks.py due`）；用交接里在途事项的关键词查知识库，命中的看全文；读相关的方案专题（`knowledge/tools/kb.py paths` 会列出来）。
3. 用几行告诉我：读了什么、查了什么、现状和交接有没有出入、你先做哪件。然后开工。

常用命令（都用上面那个 python 跑）：
- 查知识库：knowledge/tools/kb.py query "<关键词>"，全文 kb.py show <id>
- 记决定：knowledge/tools/kb.py decide --topic <话题> --title "<一句话>" --authority user --quote "<我的原话>"
- 发通知：ops/inbox.py send --task <任务名> --status DONE|BLOCKED|NEED_DECISION --summary "<一两句>"
