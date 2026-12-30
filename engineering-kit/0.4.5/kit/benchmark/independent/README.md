# 独立检索评分器

在本目录执行以下命令。只运行获准且可信的候选代码。评分器会载入指定目录的 recall.py，环境隔离参数不提供代码沙箱。评分报告会包含预期和实际正文及其引用，请只在合适的环境使用获准的测试数据，另行审阅报告的分享范围。

## 合成冒烟

```powershell
python -I -B -X utf8 smoke.py
python -I -B -X utf8 test_judge.py
```

[smoke.py](smoke.py) 在内存构造虚构标记、缺失键和默认关闭三个检查，调用 [评分器](judge.py) 与同版 [检索实现](../../memory/recall.py)。可在命令最后指定另一个可信候选目录。成功报告含 `status=synthetic_smoke`、`synthetic=true` 和 `benchmark_status=not_run`。这些结果只说明合成样例上的接口行为，不能充当独立评测成绩，也不能证明真实数据的适用性或授权。

[test_judge.py](test_judge.py) 另用临时生成的虚构输入检查缺件、重复项、指纹比对、错误预期和重复运行。该测试不会查找本地题集。

## 外置输入

```powershell
python -I -B -X utf8 judge.py ../../memory --input "<已获准的外部 JSONL 路径>"
python -I -B -X utf8 judge.py ../../memory --input "<已获准的外部 JSONL 路径>" --sha256 "<事先确认的输入摘要>"
```

命令中的尖括号和文字须替换为实际值。评分器仅在显式给定输入时评分。使用 --sha256 可核对输入字节将 CRLF 统一为 LF 后的 SHA-256，不填则 input_pinned=false。指纹仅用于复核所用输入的一致性。外置评分以 status=external_input 标记，报告对本次输入负责，不自动证明样本独立、代表性或原始出处。

每个非空行应是一个 UTF-8 JSON 对象。完整合成示例由 smoke.py 中的 samples() 构造。

| 字段 | 约定 |
|---|---|
| id、title | 非空且唯一的字符串编号，及标题字符串 |
| rows | Record 数组。每项含 id、key、source、parts、count、start、scope。parts 为 [序号, 文本] 数组。另可带 pending、state、end、parents |
| query | 字符串 key 与布尔 default_off。开启检索时 default_off 为 false，另给 at、scope、budget |
| expected | decision 为 answer、refuse 或 disabled。text 为完整文本，citations 为有序引用数组，pending 为布尔值。拒答和关闭时正文与引用须为空 |

每个有效样本调用一次 recall。应答或拒答、完整正文、引用顺序、未结标记和不得授予权限均按原有规则比较。拒答不指定具体错误码。默认关闭时另查常用遍历与下标访问。预算按正文 UTF-8 字节计算。来源真实性、存储迁移、真实权限、外部模型及生产效果均不在验收范围。

- 退出 0 代表报告标明的这次检查通过。只有查看帮助时例外。
- 退出 1 代表已执行且存在失败样本，包括候选接口调用异常。
- 未提供或无法使用输入、指纹不匹配、缺少可信候选文件等情况退出 2，JSON 报告为 status=not_run、executed=false、summary=null。命令行语法错误由参数解析器输出用法并退出 2。

需要重复核验时，比较 input_hash、candidate_hash、judge_hash、summary 和 results，另保存起止时刻。提交评分前请独立确定数据来源、样本预期与校验依据。
