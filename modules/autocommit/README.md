# autocommit · 本地提交与回退

需要把项目改动记在本地 Git 历史里时，在已授权的项目根目录运行 `python -I ops/module.py install autocommit`。卸载用 `python -I ops/module.py uninstall autocommit`。本机快照记录保留在 `ops/autocommit/`，该目录必须由 Git 忽略。已有同名文件时先核对安装器的冲突提示，勿强制覆盖。

## 先检查，再决定是否提交

`python -I ops/autocommit.py status --json` 返回开关与仓库状态，`list` 列出本模块标记的近期提交。自检只看状态。会话启动和派工检查不会执行每日提交或创建快照。安装模块也不会初始化仓库、创建作者身份或推送。建项目时的 `--no-git` 只跳过建仓。

使用独立的本地项目仓库，确认 Git 身份已配置、钩子和过滤器可信，先查看 `git status`、`git diff` 及未跟踪文件。命令覆盖**整个项目**的改动，包括未被忽略的新文件和删除项。已有跟踪的文件即使后来写入忽略规则也仍然受 Git 跟踪。不要包含私密文件。多条线共享目录时先停下其他写入，明确获准后再执行。脚本本身不推送，外部钩子的副作用由仓库配置决定。

```text
python -I ops/autocommit.py done --line demo --what "补充示例" --task demo
python -I ops/autocommit.py daily
python -I ops/autocommit.py snapshot --what "整理文档前"
python -I ops/autocommit.py undo
python -I ops/autocommit.py undo --to <提交>
```

- `done` 提交当前改动。`daily` 需手动运行，同日只整理一次。没有改动时都不做空提交。
- `snapshot` 有改动时先提交，工作区干净时只记下当前提交。记录保留最近 50 个点。没有任何提交且没有可提交改动时无法建立快照。
- `undo` 会改写工作区和暂存区，须另行确认目标和回退权限。默认选最近的快照点，显式目标在留底前解析。先把当前改动提交留底，再核对工作区和恢复路径，仅恢复受影响的文件，核对目标树后追加回退提交。被忽略的未跟踪文件不在快照内，恢复遇到同名内容会停止。回退会移走目标中不存在的文件，请先独立备份重要内容。
- `project.json` 的 `autocommit` 默认是 `{"enabled": true, "max_file_mb": 20}`，设为 `false` 可关闭。单文件上限按 MiB 计算。遇父仓、已有暂存或部分暂存、超限、隐藏改动标记、冲突、身份缺失、快照不完整等情况时拒绝继续。回退遇到链接、子模块、未留底内容或磁盘字节和留底不一致（含部分换行转换）也会停止。需要支持 NUL 路径清单的 Git。
- 退出码 0 表示完成或已明确说明无须操作，非零表示失败。操作分步骤执行，无法阻止并发写入。中途失败时可能已有暂存、留底提交或部分恢复，脚本不会擅自清空或重置。按提示核对 `git status`、`git diff --cached` 和 `git log`，确认后再处理。

套件内 `modules/autocommit/root/ops/test_autocommit.py` 用合成替身验证调用决策，不创建真实仓库或执行 Git。
