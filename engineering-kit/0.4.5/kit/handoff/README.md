# 跨执行器交接与断线核对

本模块只用 Python 3.10 标准库。进入本目录运行 `python -I -B -X utf8 demo.py`，末行输出 JSON。演示在本目录创建一个随机命名的临时 SQLite 文件，关闭重开两次，最后移除该文件。复测需要本目录可写。应用自行传入稳定的账本文件路径并保留该文件。

## v1 工单

`Order(version, project, task, round, action, resource, input_sha256, source, target, call, scope)`。版本固定为整数 1，轮次为正整数。项目、任务、资源、来源、目标和调用号均用宿主统一的小写别名，禁止用原始路径。输入只传 SHA-256 小写十六进制。示例用 `digest(value)` 对排序、无空格、ASCII 转义的 JSON 做 SHA-256。跨语言调用先约定完全相同的输入字节。工单与回执可用 `dataclasses.asdict` 转成 JSON 对象，接收端按字段构造对应类型。

- 宿主每次从当前有效权限独立生成 `Grant(order.binding, allowed, expires_utc)`，到期时间用 Unix 秒。禁止把工单内自报的权限、聊天内容或上次缓存当授权。来源和回执签发者由宿主独立确认。账本限可信宿主内部使用，宿主负责隔离读权限及检查撤销，没有内建身份认证、抗篡改或网络协议。
- `with Ledger(path) as db:` 下，`db.register(order, grant, sender=source)` 在同一个 SQLite 写事务中校验授权并登记。项目、任务、轮次、动作、资源构成唯一业务键，调用号全账本唯一。更换输入、来源、接收方或调用号不能重做同一项。所有字段共同绑定授权和回执。宿主必须复用规范资源别名、原任务和轮次，不能靠改编号绕过去重。
- `mock-put / local-only` 仅在账本内写入合成对象及其证据，返回 `Receipt(version, binding, issuer, evidence_sha256)`。宿主调用 `db.acknowledge(order, receipt, observed_issuer=target)` 匹配接收方、工单及本地效果。冲突和重复均抛出 `Refused`，应先核对。仅有回执不代表独立验收或发布授权。
- `external-observation / read-only` 仅在本地登记待核的外部事件，不能发送、确认外部成功或授权发布。无外发、发布、任务下发或自动重试接口。

## 恢复

`diagnose(db, order, signal)` 接收 `disconnect`、`Reconnecting 5/5`、`resume`，只调用 `db.status(order)`。5/5 是显示信号，无法据此推断动作成败。数据库不可读或证据不一致时保留异常并停止相关动作。

| 状态 | 下一步 |
| --- | --- |
| NO_RECORD | 尚未找到记录。核实原调用及当前权限，不自动补发 |
| LOCAL_EFFECT_FOUND | 本地效果可读。向原接收方核对迟到回执，保留原调用号 |
| ACK_VERIFIED | 证据与回执吻合，交后续独立验收 |
| RECONCILE_ONLY | 外部结果不明，立即上报，向目标端只读核对，禁止重发 |

演示用登记前断开及事务提交后延迟交回回执模拟丢联。只验证同一账本中的本地事务和重开行为。未读取真实日志，未复现真实平台断连，未改 Codex 重连策略，未验证跨主机或外部系统的执行一致性。

## 接手与缺件

按[工单输入与上报](../INPUTS.md)核直属上级、版本、读写范围及在途状态。旧单缺字段不扩权。
