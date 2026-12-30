# 按需查一项

按工单选本步名称，在新项目根运行 `python -I -B -X utf8 skills/select_skills.py request.json`。只用脱敏摘要，如 `{"text":"查知识库","named":["kb-read"],"read_only":true}`。只读须传 true，排除用 `excluded` 数组。没有 named 时仅建议名称，不读正文。先对齐就复述等待，拒绝项不补选，普通任务跳过。

| 任务 | 适用角色与名称 |
|---|---|
| 交接 | 总控、规划、执行 handover |
| 草拟派工 | 总控 dispatch |
| 知识库 | 查询 kb-read，执行记录 kb-note |
| 论文 | 总控 paper-writing-pipeline，执行 academic-paper-draft |

没有运行环境时仅按上表取 `skills/cards/<名称>/SKILL.md`，只读限查询与字段检查。总控沿用本项目 AGENTS.md，关系图见 atlas/README.md，字段检查见 skills/order_check.py。角色和权限以受信任的宿主及项目规则为准。此处不派工、不授权。
