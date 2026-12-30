# 固定预算短循环

适用于已有稳定测量入口、需要快速决定保留哪一个小改动的研究。不替代完整科研流程：独立复现和权限边界仍以总纲为准。借鉴 [Karpathy autoresearch](https://github.com/karpathy/autoresearch/blob/master/program.md) 的固定预算、只改候选、先跑基线和逐轮留档；不照搬 GPU、训练损失或无限运行。

1. **冻结**：在独立实验 worktree 提交评测脚本、业已登记的样本、主要指标/方向、最小收益与安全门槛、时限及种子。准备 `spec.json`：`base` 是该提交的完整 Git ID，`frozen` 给评测/输入的相对路径和 SHA-256，`editable` 列出精确候选路径，`command` 是相同的 argv 数组（不经 shell），`seconds` 是每次上限（不超过 900），`seeds` 至少含探针和独立复验两个种子。用本地、已审核、不会启动长期子进程的测量入口；脚本不是网络/写入沙箱。
2. **先跑基线**：用冻结提交，按探针和复验各跑一次；评测读 `AUTOLOOP_SEED`，最后一行输出 `{"metric": 0.0, "checks": {"correctness": true}}`。收据目录放 worktree 外，测试数据和临时文件同样隔离，不连现用服务、真实私库或外部模型。
3. **单步实验**：每轮只改一个可解释变量，提交候选后用相同入口、种子和时限。例：`python ops/autoloop/fixed_round.py --worktree <独立目录> --spec <冻结清单> --out <收据目录> --trial baseline --seed 1373`；候选改为 `--trial candidate`。脚本检查冻结文件、候选路径、运行前后状态并附加 `results.tsv` 和每次 JSON 日志。
4. **裁决并续跑**：只有探针和独立复验均过阈值及门槛，才标 `keep`；持平则优先简单方案，其余标 `discard`、`crash` 或 `timeout`。写明对照数、适用范围和未证实项。未采纳的提交、日志不抹掉，下轮从上一个保留基线起步；预算到头或连续无收益则停。脚本的 `measured` 只表示测量通过，不表示采纳、可上线或可用未见数据调下一轮。
