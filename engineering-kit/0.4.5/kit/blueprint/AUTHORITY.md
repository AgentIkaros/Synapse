# 离线上报与决定归集

只生成本地草案。没有发送、批准、派工、执行或发布接口。通过代表结构和绑定检查合格，不能当作操作许可。只使用合成别名和脱敏证据引用。

在本模块目录运行 `python -I -B -X utf8 test_authority.py`。集成示例从 kit 导入。

```python
from blueprint import authority
now = 2000000000
plan, host = authority.fixture(now=now)
view = authority.evaluate(plan, host, now=now)
assert view["ok"] and not view["sent"] and not view["executed"]
assert [g["to"] for g in view["groups"]] == ["owner", "build"]
```

`fixture(plan=None, *, now=2000000000)` 接收可选的合成计划并返回深拷贝与演示宿主。它为测试从计划构造模拟身份和决定，不得用来确认真实身份或权限。真实接入需要独立受保护的宿主验证来源、实际身份、时钟、快照新鲜度与撤销状态，再传入快照。此函数没有鉴别伪造宿主、跨快照防重放或真实凭据核验能力。

## 输入

- plan 含 project、version、lines 和 milestones。线路依据 id、parent 建树，只有一条根线的 parent 为 null，owner 为保留目标。里程碑依据 id、line 和正整数 round 核对。若另带 lead 必须与根一致。标签不参与授权，工作依赖 edges 与整体 schema 由外层校验。
- host 含 project、version、lead、confirmed、expires_at、独立核实的 identity、完整 lines 和 milestones、requests、decisions。identity 含 project、version、line、confirmed、expires_at。两处 confirmed 均须严格为 true，根及其身份与完整层级均须一致。时间采用正整数 Unix 秒，起点含、终点不含。
- 每项请求必须具备 id、project、version、line、to、milestone、round、action、scope、object、reason、evidence、reversible 和 platform_ok。末两项为布尔值。除轮次、时间和布尔字段以外，业务标识和原因、证据引用一律为 1–20 位小写英文开头的英文数字或连字符别名。只允许总控草案指向 owner，子线严格指向直接上级。上级另行形成自己的草案时须有独立请求，不能自动提升子线请求。
- 每项决定沿用请求绑定字段，去掉 platform_ok，另加 confirmed、starts_at、expires_at 和 status。status 仅支持 approved、denied、expired、revoked。平台能力由当前宿主逐项核对。版本、层级、里程碑与快照不符时整批拒绝。相同请求编号或同项目、版本、线路、里程碑、轮次、动作、范围、对象有冲突时不采信。无关决定不影响其他对象。

## 输出

- ok 为 false 时 reason 给出首个结构错误，所有列表清空。无论结果如何，sent 和 executed 恒为 false。
- routes 为 line 与 to 对照。groups 仅归集没有决定且平台能力齐备的待决定项，按当前项目和版本下的 line、to、scope、action 分组。每组 draft 为 true，items 保留完整逐项请求。任何草案都不能声称已上报。
- covered 仅列唯一、在有效期内、宿主确认、平台可用且所有绑定字段精确一致的已有批准，用于提示无需重复确认。blocked 逐项列出原因数组 reasons，包括过期、撤销、拒绝、未确认、尚未生效、平台缺权、绑定不符和冲突。没有批量批准语义。
- duplicates 仅统计本次输入完全相同的重复请求。相同编号内容不同则整批拒绝。跨次处理依赖宿主保留最新状态，本模块无持久化。
