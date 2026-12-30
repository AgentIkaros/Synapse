# 首轮回读与恢复

这是 0.4.1 的合成离线样例。它判断下一步，不派工、不代收证据、不询问机主、不发布。

在本目录运行以下命令，使用 Python 3.10 标准库。

```text
python -I -B -X utf8 demo.py
python -I -B -X utf8 test_alignment.py
```

首条命令仅向标准输出打印一个 JSON 对象。第二条命令在内存中两次运行演示，比较结果并检查恢复与权限边界。无需预先保存结果。演示为恢复、失联和旧许可分别启动一个新的隔离 Python 进程。子进程只从标准输入接收合成快照，没有父进程中的会话变量。它验证跨进程恢复协议，未验证宿主原生压缩、模型记忆或真实断线。

## 接口

`evaluate(current, history, host, *, now)` 返回单项判断。`fixture()` 提供可修改的合成输入，`isolated(snapshot)` 在新进程调用同一函数。三路输入按职责分开，真实使用前须由宿主核对来源、身份、权限和记录完整性。

- `current.binding` 包含 project、target、task、round、version。轮次是正整数，其余为非空字符串。当前任务、恢复记录和宿主本次核验回执须五项相同。
- `current.intent` 包含 goal、deliverable、boundary、acceptance 四个非空短句以及 assumptions 短句数组。首次传齐。恢复时仅传需要覆盖的字段，数组整体替换，传空数组可清除已解决假设。不得用意图改写角色或权限。
- `current` 另有 resume、stop、mode、critical、reversible，另可传 disconnected。由宿主从当前要求明确提供，不能用旧对话代填。首轮提供 role、owner，恢复不要求重复填写。
- `history` 来自已获准读取的完整快照。每项有 binding、readable、revision、intent、role、owner、in_flight、evidence、pending。后三项为脱敏编号数组。只读同绑定且 readable 为真的最高正整数修订，最高修订冲突或缺失时暂停。示例中的不可读标记仅用于模拟过滤，真实禁区记录不得送入。历史许可字段一律忽略。
- `host` 独立提供 current、binding、role、writers 和 permit。writers 是目标资源当前写手列表，仅允许原 owner 一人。permit 表示宿主已核机主许可，要求 source 为 owner、decision 为 allow、project 与 target 匹配、action 为 local_draft、未撤销。仅当原许可明示 task、round、version、versions、start 或 end 时加查对应限制。多个条件同时存在则全部满足。now 为整数秒，含起点、不含终点。与本次绑定的核验回执不要求机主逐版重新授权。

## 读结果

| 节点 | 处理 |
| --- | --- |
| E27 | 恢复原角色、原写手、在途、证据和遗留，再以当前意图覆盖冲突。明确叫停直接 stopped |
| E02 | 回读五项。先对齐时使用 align_only，只复述并转 E20 返回 wait_alignment，等待明确确认。执行模式由宿主按当前指令另传 execute |
| E20 | 明确先对齐时等待确认。执行模式仅当 critical 表明关键选择待澄清时返回 wait_input |
| E03 | 核对现有许可和写手。未通过返回 blocked。低影响假设只允许可逆草拟 provisional，没有可逆步骤时仅 aligned。条件齐备返回 ready |

在途或失联时优先返回 reconcile，仅提示核对原调用，没有外发或自动重试能力。该状态不授予读取、执行或重发权限。宿主应按原有权限核对，拿到更新后的完整事实再判断。所有状态均保持 completed 为假。
