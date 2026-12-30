# 工作图与已验进度

本地只读函数 `graph.project(plan, facts, *, now)` 接收两个独立 JSON 对象和非负整数 Unix 秒。它返回新字典，结构或绑定不合法时抛出 `ValueError`，调用方应显示数据不可用，不能保留旧结果冒充最新核验。没有网络、持久存储或执行授权。Python 3.10 标准库即可。

## 最小示例

```python
from graph import project

plan = {
    "schema": "work-map/1", "project": "example", "version": "v-one",
    "lines": [{"id": "lead", "label": "统筹", "parent": None}],
    "milestones": [{"id": "check", "label": "验证", "line": "lead", "round": 1}],
    "edges": []
}
facts = {
    "project": "example", "version": "v-one",
    "reviews": [{
        "id": "check", "round": 1, "author": "lead", "reviewer": "audit",
        "decision": "passed", "proof": "a" * 64, "at": 10, "expires": 50
    }]
}
assert project(plan, facts, now=49)["verified"] == 1
assert project(plan, facts, now=50)["verified"] == 0
```

示例摘要仅为占位。宿主必须对计划版本做不可变绑定，版本变化后禁止把旧快照改标签复用。宿主单独提供完整、最新且已核验来源的快照，确认实际证据、审查者身份、独立性和撤销信息。不得接受规划模型代填审查事实。此模块只比较规范别名和字段，不能识别一人多名、被替换的文件、被省略的撤销记录或跨快照重放。宿主应使用唯一且不含业务内容的公开别名和脱敏标签，仅向获准界面提供证据摘要。

## 数据约束

- 上例和以下边的字段均为封闭集合。标识、项目、版本与角色别名须符合 `[a-z][a-z0-9-]{0,19}`。标签限 1 至 12 个汉字或英文字母。没有路径、颜色、样式、脚本或自由说明字段。字符检查无法判断词义，公开前仍需宿主核对脱敏。
- 一棵上级线树，唯一根的 parent 为空值，最多 9 条线含根。至少一个里程碑。线与里程碑编号全局唯一。轮次为从 1 连续编号的正整数，多条线可并行。
- 每条边形如 `{"source":"design","target":"check","kind":"depends"}`。source 是前置里程碑。depends 连接同轮，gate 指向严格更晚轮次，可跨多轮。只有显式边约束先后，父子关系、轮号本身不会自动添加依赖。拒绝自环、重复、悬空、层级环和依赖环。
- 每个里程碑至多一条审查记录。author 必须等于所属执行线编号，reviewer 必须是宿主确认的规范别名。decision 限 pending、passed、failed、revoked、error。proof 为空串或 64 位小写十六进制 SHA-256，非空摘要在同一快照中全局唯一。时刻满足 0 ≤ at < expires，过期边界不含 expires。
- 缺记录表示尚无审查信息。只有快照完整且宿主可信时才可用空列表。缺信号不能伪造空快照。

## 消费结果

顶层字段为 project、version、verified、total、nodes、lines、rounds、edges。展示“已验 verified / total”，不推算百分比、剩余工时或任务运行状态。nodes 和 lines 保持输入顺序，rounds 按轮号升序，edges 为原边副本。

| 位置 | 字段与含义 |
| --- | --- |
| nodes | id、label、line、round、state、proof、blocked_by、upstream、downstream、gate_in、gate_out。仅 verified 显示 proof |
| 直接关系 | upstream 与 downstream 包含跨轮边；gate_in 与 gate_out 仅列跨轮关系。四者均为里程碑编号数组。blocked_by 列未通过的直接前置编号 |
| lines | id、label、parent、children、milestones、verified、total。children 和 milestones 仅列直接成员编号。计数含下级，不能对父子重复求和 |
| rounds | round、verified、total。每个里程碑只计入一轮 |

先按依赖顺序核对，任一前置未验即 blocked（待依赖），撤销或过期会逐层传递。无阻塞且无审查记录为 ready（就依赖而言可开始，不授予权限）。未来记录为 invalid。其后依次识别 revoked（撤销）、error（审查错误）、failed（审核未过）、expired（已过期）、pending（待证或待审）。passed 还须有证据、审核者与作者不同、审核时间严格晚于所有前置审核时间，否则 invalid，需要重新核验。其余为 verified。此图只表达审核结论，不能主动派工或批准发布。

## 合成复跑

进入本目录执行 `python -I -B -X utf8 test_graph.py`。测试文件的 `sample()` 提供倒序输入的三轮五节点样例。把 b 的审查改为 pending 且 proof 置空，预期已验 2 / 5，c 等待 b，d 等待 c。另测撤销、时间倒置、证据复用、结构错绑和 3000 节点长链。无真实项目或线上服务接入。
