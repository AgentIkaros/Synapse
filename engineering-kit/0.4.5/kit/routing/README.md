# 离线选择器 0.2

在本目录运行 `python -I -B -X utf8 demo.py`。需要 Python 3.10+，仅用标准库。成功返回一行 JSON，失败退出非零。查看 [合成配置](example.json) 或将发行根下的 `engineering-kit/0.4.5/kit/` 作为标准 Python 导入目录。

```python
from routing import choose, example
request, capabilities, grant, now = example()
decision = choose(request, capabilities, grant, now)
print(decision["profile"], decision["reason"])
```

`choose` 是纯函数。仅 `example` 读取随包样例。任何返回均为 `dispatch=false`。拒绝时 profile、model、effort 为空。选择成功只表示输入满足候选策略。调用方可移除本模块回退，不产生后台任务、持久设置或额度支出。

## 输入由谁提供

- 工作单 request 须含带版本的 task、规范化执行者 actor 和作者 author 标识、role、data、tools、mode、risk、difficulty。工具是无重复字符串数组。模式限 offline。风险为 low、medium 或 high，难度为 simple、normal 或 complex。角色独立指定，复杂度不改变角色。可省略 profile、model、effort。省略 profile 只考虑 Astra，显式固定的型号或档位与策略冲突即拒绝。未知字段拒绝。
- 上级授权源单独提供 grant，包含逐字段相等的工作单、布尔 approved=true 和 expires_at。工具顺序也要匹配。样例两张卡仅模拟授权关系。真实使用须由上级核准授权、身份别名、数据分类、作者集合、任务版本与内容绑定，不可把请求自动复制成批准。单作者检查忽略大小写。多作者或身份关系不明时上级应拒绝签发。
- 可信观测端提供 capabilities。每个 harness、model、effort 组合唯一，须确认 available、实际 version、支持的 tools 与 modes、no_paid 为真且 quota 所有适用窗口均有效。每条记录使用同一份完整观测的 observed_at 和 expires_at。若来源分时刷新，取最早失效时间。每个 bucket 唯一，remaining_pct 在 (0,100]，reset_at 严格晚于 now。不同窗口不相加，额度不跨模型借用。所有时间使用 UTC Unix 整秒。外部须保证窗口无遗漏、时钟可靠、适用账户一致。读取不到完整额度或无付费保证时传空值，禁止用样例补全。程序可见或模型列表不能证明实际档位、可调用或免费。
- 本模块不读取账号，不验证签名，也不发现本机 CLI。输入须为可信来源的 JSON 基本类型。演示时钟与比例完全虚构。

额度窗口在本契约内按来源加前缀，例如 `codex-primary`、`dsh-short`。Google Antigravity 的两个本地别名 `agy-weekly` 与 `agy-short` 都必须具备，且每项均须有效。别名只用于校验来源，不代表各服务会固定提供同样的窗口。真实宿主应独立确认账户、型号与全部适用窗口的对应关系，未知就拒绝。


额度比例和时钟仅用于虚构离线演练；合法取值范围属于输入校验，不构成使用者的人工审批阈值。实际预算、授权条件和可用能力由宿主独立配置与核实。

## 离线示例策略

表中标识和档位是本版选择器的固定比对值。它们不会写入个人设置，也不表示用户已选择某个模型。真实接入另核可用版本、授权和预算。

| profile | harness | model 和实际版本 | 档位和边界 |
|---|---|---|---|
| astra | codex | gpt-6.3-astra | execute 用 medium，orchestrate、architecture、audit 用 max，作者不得自审 |
| agy | agy | gemini-4-neon-medium | 显式选择，medium，只允许低风险 execute，限 synthetic 或 public |
| deepseek | dsh | deepseek-flash，实证版本须为 DeepSeek-V4.1-Flash-1214 | 显式选择，high，只允许低风险 execute，限 synthetic、public 或已脱敏 redacted |

Astra 同样仅支持 synthetic、public、redacted。模型和档位按本包策略精确比较，禁止静默换档。版本值来自能力观测，旧版 profile 的适配器版本和 API 别名均不能替代实际观测。未知能力先补证据。重新选择要重新核对授权，禁止失败后自动跨端重发。

## 验证范围

[回归入口](demo.py) 覆盖默认选择、显式选择、授权错绑、自审、版本漂移、时间与额度、工具和数据边界。仅验证本地规则。未验证真实模型、登录、传输、计费、任务执行和独立验收。

_BINDINGS 中的型号和档位用于演示本地协议匹配，不设置宿主默认路由，不代表当前可用或已经授权。更换适配器前须校验宿主支持的模型、权限与工单兼容性。

本套件的型号、宿主标识和资源分档仅演示本版离线兼容协议。实际接入前请重新核验供应商文档、权限和额度，不从样例推定真实配置。
