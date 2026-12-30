# 离线验证口径

以下命令在发行根下的 `engineering-kit/0.4.5/kit/` 运行。工单专项检查和浏览器回归均须[另行运行](assign/README.md)，不包含在 `kit.py test` 中。新架构见 [V9 图和接口表](architecture/README.md)。只对明确允许的项目启用多线。依赖紧密和共用写入的任务按顺序执行，可独立产出的任务才拆分。参考 [多智能体规模与协调研究](https://arxiv.org/abs/2512.08296)、[官方子智能体说明](https://learn.chatgpt.com/docs/agent-configuration/subagents)和[交接机制](https://openai.github.io/openai-agents-python/handoffs/)。图中角色与并发上限是本方案的取舍，实际以授权和可用工具为限。

| 命令 | 预期和解释 |
|---|---|
| `kit.py test` | 运行公开可执行检查，统计范围为 `scope=public_checks_only`。包括新建与覆盖拒绝、选型、角色检查、工单、交换、模拟工具、记忆开发检查、合成冒烟和科研。原数据评测明确列为 `not_run`，不是通过；只写一次性合成目录。 |
| `kit.py memory-demo` | 显式运行记忆合成冒烟，不能当作原数据评测、独立盲测或记忆能力成绩。 |
| `kit.py restore` | 四次新进程恢复，每次请求协调人实施和代独审。无检查对照是特意放行的桩，8 次均可过。绑定后应拒绝 8 次。单列其余否定用例。不能据此宣称原生模型更少忘记职责。 |
| `kit.py reconnect` | 重开 SQLite，模拟断连、权限拒绝、已落地无回执、回执错绑与未知外部结果。只发生一次合成本地效果，真实外发为零。 |
| `kit.py simulate` | 规划、总控、模拟执行和独审四种职责，离线传递工单，中途断线，恢复后核对证据，保留待验项。此处的角色均为本地程序测试对象，没有调用真实模型或真正完成独立审计。 |
| `kit.py exchange` | 两个临时项目只分享受控的合成单位事实。撤回、到期、换版与来源断开后旧引用和衍生失效。环境不支持的真实链接检查在 skipped 单列。 |
| `kit.py score` | 在内存重放三种历史提示条件的合成操作轨迹。它是兼容性回归，不能当成新提示的实测成绩或真实 token 收益。 |

上表省略 Python 前缀。用 `python -I -B -X utf8 kit.py test` 获取结果。分发件缺省不会把本机路径回传给服务。测试目录须可写，禁止在受限真实项目或有并写者的目录试跑。

另有 architecture 核对三图、契约与入口，align 测首轮回读和新进程恢复，study 走查科研与完整归档，explore 真实执行离线合成小试。

## 外置评测与合成冒烟

本包不包含原记忆评测与独立基准数据。常用建项、工单、看板和图谱无需这两份数据；本次变化影响默认评测覆盖与旧成绩复现，不将缺失数据伪装成通过。外置文件的内容、再分发权和隐私由使用者另行核准，不能从程序可读取推断已获授权。

以下均在 kit 目录运行。`/approved/...` 仅作路径占位，请替换成已获授权的实际绝对文件路径，并保留引号；不要把私人输入打包或提交到工程。

```powershell
python -I -B -X utf8 kit.py memory-demo
python -I -B -X utf8 memory/demo.py --smoke
python -I -B -X utf8 benchmark/independent/smoke.py
```

上述入口仅做合成冒烟。记忆直接入口的 `--smoke` 与 `--input PATH` 互斥；不带参数或输入无效时退出 2，结果为 `not_run`。有获准外置数据时才使用：

```powershell
python -I -B -X utf8 memory/demo.py --input "/approved/memory-cases.json"
python -I -B -X utf8 benchmark/independent/judge.py memory --input "/approved/cases.jsonl"
```

独立评测可另加 `--sha256 <LF规范化指纹>`，只核对本次外置 JSONL 输入；不能套用旧指纹认定是同一原集。未提供输入时该评测退出 2，结果为 `not_run`。指纹相同只说明对应字节，不能证明来源、权利、独立性或适用性。详细输入契约分别见 [记忆说明](memory/README.md) 与 [独立评测说明](benchmark/independent/README.md)。

`kit.py test` 中各字段分开解释：

| 字段 | 口径 |
|---|---|
| `scope=public_checks_only` | 仅汇总本版公开可执行检查，不能称为含原评测的全量通过。 |
| `memory_synthetic_only` | 记忆合成冒烟；只验证基本执行流程。 |
| `memory_independent_smoke` | 独立入口的合成报告，标识 `synthetic_smoke`；不是未见题评测。双跑一致只说明合成样例一致。 |
| `memory_evaluation`、`memory_independent_replay` | `status=not_run`、`executed=false`、`reason=external_input_required`；缺少外置输入，不计为通过。 |

通过数、总数、跳过及未执行分别报告；不得把合成例数与原集例数合并，不沿用旧集的固定总数、得分或指纹，不从本次冒烟外推准确率、token 收益或真实能力。`kit.py score` 是独立的虚构轨迹重放，入口和统计解释不变，不读取外置评测。
