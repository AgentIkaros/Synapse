# 可选模块 data：数据目录清单与生命周期

## 干什么、什么时候需要

项目会产生大量数据目录（运行结果、备份、导出、截图、演练、临时大文件），时间一长，没人说得清哪个能删、哪个是唯一原件、哪个有隐私内容。装了这个模块：
- 每个数据目录根放一份 `_DATA.json`：用途、能不能重新生成、是不是唯一副本、类别（hot / backup / cold / scratch）、保留规则、**access**（智能体能不能读）、最后确认日期。
- 只读扫描器给每个目录出状态：没清单、过期、唯一副本快到期、副本不够、跟着的决定失效、超预算、自动清理卡住、该复核了、疑似没人用、搬了家……出一页摘要和删除候选。
- `access` 是 `deny` 或 `metadata_only` 的目录自动登记进项目守卫，智能体读、列、搜都会被拦；扫描器也不进 `deny` 目录。
- 清单由智能体管：按规则表和证据判定各字段、直接写入，每项带依据；证据不足的按保守值写，报告里单列，智能体补查后自己改。
- 删除要用户确认：先列删前清单，用户在对话里逐项打字确认（或确认一个列明了各项的批次）后，智能体执行，逐个文件删、删完核对。生成的 `.delete.ps1` 只调用原工程的 `data.py delete-run`，同样要检查确认记录和当前清单。原解释器、目录或脚本不可用，或执行策略不允许时，停止并报告。不要继续运行旧版生成的直接删除脚本。

数据目录很少、都能随时重新生成的项目用不着它。

## 一句话装、卸

- 装：对智能体说“给本项目装 data 模块”。它运行 `<python> ops/module.py install data`。
- 不要提醒 hook：说“装 data 模块，不装 hook”，运行 `<python> ops/module.py install data --no-hooks`。`project.json` 记下 `hooks: "off"`，以后更新也不会自己装上；要启用运行 `ops/module.py hooks data on`，再关 `hooks data off`。这个开关只管提醒 hook：`deny`、`metadata_only` 目录照样登记进守卫，照样拦。
- 卸：说“卸掉 data 模块”。它运行 `<python> ops/module.py uninstall data`。目录里的清单、报告都留着；守卫里登记的 deny 目录**不撤**（撤了禁区就露出来了），要撤请自己改 `project.json` 的 `guard`。

## 装进项目后多了什么

- `modules/data/RULES.md`：规则；`AGENTS.md` 多一行指针。
- `modules/data/tools/data.py`：`new`、`report`、`check-new`、`auto`、`draft`、`confirm`、`update`、`rules`、`candidates`、`delete-plan`、`delete-batch`、`confirm-delete`、`delete-run`、`refs`、`register`、`status`、`guard-sync`、`hook`。
- `.synapse/host.json` 多一个 PostToolUse hook：新建了数据目录却没清单时提醒（只提醒，不拦；`--no-hooks` 装的没有）。
- `knowledge/tools/storage_scan.py`：空间盘点（`--summary`）。
- 开工自检运行 `check-new --brief`，只提示近期缺清单的目录、无效清单和未生效的覆盖。查询登记表不会创建报告目录。
- `kb.py status data:<id>` 能查某个目录的现行状态；`kb.py triage` 列出“跟着的决定已失效”的目录。
- 报告目录 `ops/data/`：`report.json`、`SUMMARY.md`（给人看，按项目分组、严重的在前）、`registry.json`（登记表）、`scan_state.json`（遍历断点和结果）、`cache.json`（各目录大小）、`drafts/`、`candidates_*.tsv`、`delete/`。

## 清单字段

必填：`purpose`、`regenerable`（yes / costly / no）、`unique_copy`（true / false）、`tier`（hot / backup / cold / scratch）、`retention`、`access`（open / metadata_only / deny）、`last_verified`。
自动填（`new`、`confirm` 填）：`schema`、`id`、`project`、`created`、`created_by`。
可选：`sensitivity`（credential / personal / none）、`basis`（各字段的判定依据）、`basis_insufficient`、`rule`（命中的规则 id）、`owner_line`、`producer`、`source`、`regenerate`、`copies`（`[{"path", "kind", "verified"}]`）、`min_copies`、`legal_hold`、`consumers`（`[{"kind": "script|task|decision|line|human", "ref"}]`）、`size_budget_gb`、`managed_by`（`{"name", "success_stamp": 清理成功时会更新的文件, "max_age_hours"}`）、`review_by`、`notes`。

保留规则：`{"rule": "expires", "at": "2027-01-31"}`、`{"rule": "max_age_days", "days": 7}`、`{"rule": "keep_last", "n": 3}`（子目录只留最新 3 个）、`{"rule": "keep_within_days", "days": 14}`、`{"rule": "follows_decision", "decision": "d-…"}`、`{"rule": "forever"}`、`{"rule": "review"}`；可加 `"then": "delete" | "move_cold" | "review"`。

## 状态码

| 状态码 | 意思 | 级别 |
|---|---|---|
| `unique_expiring` | 唯一副本 14 天内到期 | 高 |
| `under_copies` | 副本数少于 `min_copies`（唯一原件缺省要 2 份） | 高 |
| `over_budget` | 超过 `size_budget_gb` | 高 |
| `managed_stalled` | 负责清理它的任务很久没成功 | 高 |
| `no_manifest` | 大目录（缺省 > 1 GB）或名字像数据目录的，没有清单 | 警告 |
| `invalid_manifest` | 清单坏了或缺必填项 | 警告 |
| `rule_stale` | 跟着的决定被覆盖、撤回或不存在 | 警告 |
| `review_overdue` | 过了复核日（缺省 hot 90 天、backup 30 天、cold 180 天） | 警告 |
| `expired` | 按保留规则已过期（进候选） | 候选 |
| `orphan_hint` | 没写使用者、引用扫描 0 处、30 天没写入 | 提示 |
| `moved` | 同一个 id 出现在两处 | 提示 |
| `weak_basis` | 依据不足，按保守值写的清单，等智能体补查 | 提示 |
| `rule_conflict` | 上级的删除型保留规则碰到唯一副本、法律保留或永久保留的子目录（子目录不继承，永远不进删除候选） | 高 |
| `ok` | 正常 | 信息 |

## 接入步骤

1. **指定扫描哪些根目录**：缺省只扫项目目录。项目的数据在别的盘或目录的，加进去：
   ```
   <python> ops/module.py config data roots=.,<另一个根目录>
   ```
   引用扫描找“谁在用它”时搜哪些地方，用 `ref_roots` 配（缺省也是项目目录）。用户级隐私禁区和项目守卫禁区一律自动排除，不用写。
2. **先扫一遍**：`<python> modules/data/tools/data.py report`，看 `ops/data/SUMMARY.md`。第一次通常是一串 `no_manifest`，这就是要补清单的待办表。每个根只走一遍（每个目录只读一次目录项，大小自底向上累加）；符号链接和 junction 只记路径，不进去。单次限时（`budget_s`，缺省 60 秒），到时间已经算完的照常出报告，没走完的记断点，下次 `report` 从断点接着走。目录很大（几百万个文件）时，第一次可以调大 `budget_s` 或连跑几次。
3. **给存量目录补清单（智能体做，不用问用户）**：
   ```
   <python> modules/data/tools/data.py auto
   ```
   它出草稿（`ops/data/drafts/`），按规则表判定每个字段并写一行依据，然后直接写进各目录。规则表（`data.py rules` 看全表）：
   - 凭据、登录态、令牌、密钥 → `deny`、`sensitivity: credential`、不可再生、唯一副本、`review`（名字、路径或里面有一个 `.pem`、`.key`、`id_rsa`、`.env` 之类的文件就算）；
   - 账号数据、结算证据 → `metadata_only`、不可再生、唯一副本、`legal_hold`、`forever`；
   - 存档原件、用户自己产出的原始资料 → 不可再生、唯一副本、`forever`；
   - 编译产物、包缓存和虚拟环境、日志 → 能再生、`open`、30 天；安装介质 → 能再生、`open`、180 天；临时文件 → 7 天；
   - 备份、快照、转储 → `metadata_only`、副本、90 天内的留着；
   - 都对不上 → 保守值（`deny`、唯一副本、`review`），照样写入，报告里列为 `weak_basis`，摘要单列一节。智能体补查证据后 `data.py update <id> --set ... --evidence "..."` 改。
   要逐个看的，先 `data.py draft`，核对草稿和依据后 `data.py confirm <草稿 id> [--set 键=值 --evidence "<证据>"]`。
4. **项目覆盖（按类别定 access）**：先记决定，再在 `project.json` 写
   ```
   "data": {"access_overrides": {"database": {"access": "open", "decision": "<决定 id>"},
                                 "vm": {"access": "open", "decision": "<决定 id>", "paths": ["vm/**"]}}}
   ```
   类别是 `data.py rules` 里的规则 id，或者别名：account（账号和结算证据）、archive_original（存档原件）、db（数据库）、vm（虚拟机磁盘）、archive（压缩包）等；`paths` 可选。每份清单记 `access_source`，看得出最终 access 是规则、覆盖、证据还是保守值给的。旧写法照样认（凭据三类的特例）：
   ```
   "data": {"credential_access": "open", "credential_access_decision": "<决定 id>",
            "credential_access_rules": ["credential", "account-evidence", "originals"], "credential_access_paths": ["<路径或通配>"]}
   ```然后 `data.py auto`：已有的清单按覆盖改、依据写决定 id；新目录直接按覆盖判。没写决定 id、决定不在或不是现行的不生效，自检提示。覆盖撤了或缩小，`auto` 把放开过的收紧回缺省。用户级隐私禁区（`privacy_guard.json`）和项目 `guard.deny_paths` 不受覆盖影响，守卫照拦。
5. **隐私目录**：判成 `deny` 或 `metadata_only` 的自动登记进守卫。用户级隐私禁区和项目守卫禁区不扫、不出草稿、不写清单。`access` 往开放方向改必须带 `--evidence`；凭据类不许改。想先看看会登记哪些：`data.py guard-sync --print`。
6. **新目录**：以后新建数据目录一律 `data.py new`。hook 和开工自检会提醒漏写的。
7. **派活**：派发单写“本任务会产生哪些数据目录、类别、保留规则、access”，完工回报写清单路径。

## 常见问题

- **目录里有 junction 或符号链接**：扫描器不顺着进去（Python 3.10 上 junction 也会被当成普通目录，这里按 reparse 属性位判断）；`refs` 会把指向某个数据目录的链接列为引用。删前清单也不顺着链接列文件。
- **项目里本来就有 `knowledge/tools/storage_scan.py`（项目自己的版本）**：装模块时不覆盖它，模块版另存为 `storage_scan.py.data-<版本>`，安装输出和开工自检会提示。确认要换成模块版：`ops/module.py install data --overwrite`（旧的改名 `.bak-<版本>` 留着）。data.py 本身不依赖 storage_scan.py。
- **引用证据里全是报告、日志**：引用扫描缺省不看 `logs`、`generated`、`views`、`reports`、`drafts`、`_removed`、`build`、`dist`、`tmp` 这类目录（`ref_exclude`，可以改），也认得出 data.py 自己写的报告和草稿（被拷到别处也算），不当成证据。
- **扫描时占 CPU**：data.py 把自己降到 BelowNormal（非 Windows 是 nice +10），每次报告和摘要第一行都写着实际的优先级；写的不是 BelowNormal 就是没降下来，原因也写在那里。
- **很多同名目录（每个 worktree 都有 build、android）**：清单和草稿的 id 带路径的短哈希，不会撞；万一撞上，草稿不覆盖，报“重名没写”。

- **扫描很慢**：大目录第一次要算一阵子，低优先级运行、限时，没算完下次接着来。可以把冷归档这种只有偶尔变的目录单独放进 `roots` 末尾，或者调大 `budget_s` 跑一次。
- **一个目录误报 `no_manifest`**：它确实大、又没有清单。补一份（哪怕 `review`），或者它其实是代码目录，就挪到不扫的地方，或者把清单写在上一级。
- **`deny` 目录的清单要改**：智能体按 id 改，`data.py update <id> --set 键=值 --evidence "<证据>"`，工具代写，智能体不用碰目录本身。
- **想删过期目录**：`data.py candidates` 看候选；`data.py delete-plan <id>`（或 `delete-batch <id> ...`）出删前清单，原样列给用户；用户在对话里打字确认（原话点到每一项或批次名）后，`data.py confirm-delete <id 或批次名> --quote "<原话>"`，再 `data.py delete-run <id>`。执行前对照确认再核一遍，路径或大小变了就不删；逐个文件删，删完核对，写报告。别的会话转来的确认要带原话和时间（`--relayed-by`、`--said-at`）。凭据类、唯一副本、法律保留、永久保留、禁区永远不删。
- **决定撤回后报 `rule_stale`**：说明保留期依据的决定不在了。智能体查现行决定（`kb.py query`）改保留规则，查不到就改成 `review`，用 `data.py update`。
- **只读、冻结的目录**（比如发布包的 payload 设成了只读）：`auto` 不退出，也不改 ACL。缺省把清单集中存到 `ops/data/manifests/<id>.json`（带目录路径），扫描器按路径认，摘要里单列“清单集中存放（目录只读）”。不想要清单的，`ops/module.py config data readonly_manifests=skip`，这类目录跳过，列为“无法写清单（只读/权限）”。扫描时读不了的目录跳过，列为“读不了的目录（权限）”。为什么不写在上级目录：上级常常也是冻结的，而且一个上级下面会有好几个，集中存放按路径对得最准。
- **依据从哪来**：除了目录名和路径，还看标记文件（`PG_VERSION` 等）和 WAL 段、扩展名的个数和字节占比（二进制、媒体、数据库、虚拟机磁盘、压缩包、安装包、发布包）、构建工具的特征（`gradlew`、`.gradle`、`build.gradle`）、顶层有没有 `.git`、在 git 工作区里是不是被 `.gitignore` 忽略、项目脚本或计划任务是不是往里写、一年没写入（记 cold）、同名同大小的目录（互为副本）。每条都写进 `basis`。
- **代码目录被当成数据目录**：抽样里大多是源码和配置的目录会被认出来，不出清单；项目根和它的上级也不出。
- **判错了**：智能体补到证据就用 `data.py update` 改；规则表本身要调的（项目特有的目录名），告诉模板那条线。
- **增长报警**：一个没清单或超预算的目录 24 小时内长了 10 GB 以上（`growth_alert_gb`），`report` 会往收件箱发一条要用户定的事。
