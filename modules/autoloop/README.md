# 可选模块 autoloop：自主迭代研究 v3.1.0（方向组合、假设池、中途检索、经验库、并行调度、结果库与机械门禁）

## 干什么

提供纯 Python 标准库的双模型自主迭代科研框架。调度器可以识别早期的状态格式与单线目录布局。首次运行或续跑前请先核对[正式运行条件](#正式运行条件)。
- `ops/autoloop/OUTLINE_TEMPLATE.md`：科研自主迭代总纲模板 v2.0（假设池、切分契约、级联探针、五道门禁、复现关卡、停机与转写作门槛）；
- `ops/autoloop/auto_driver.py`：v3.1.0 调度器（监督/执行双模型、受控 worktree 并行、状态脏字段清理、门禁联调、边际收益停机与二期转写作钩子）；
- `ops/autoloop/hyp_pool.py`：假设池（`auto/hypotheses.jsonl`）、优先级/Elo 成对排序、依赖阻塞与 `write_scope` 冲突选批；
- `ops/autoloop/results_db.py`：结构化 SQLite 结果库（`auto/results.sqlite`，7 张表）、定长摘要（`<= 8000` 字）、`结论汇总.md` 视图与 `release` 单一数源导出；
- `ops/autoloop/gate.py`：五道机械硬门禁（`G-TIME` 时间闸、`G-SCOPE` 写边界闸、`G-NUM` 数字与判据一致性闸、`G-SPLIT` 切分防泄漏闸、`G-CHEAT` 静态反作弊与预算审计）；
- `ops/autoloop/repro_runner.py`：独立干净子进程复现关卡（结论升格 `confirmed` 前必须由另一分支或另一种子复现通过）；
- `ops/autoloop/agy_settings_template.json`：Google Antigravity CLI（`agy`）演练用配置模板，不授予任何权限；
- `ops/autoloop/portfolio_mgr.py`（v3）：方向组合台账 `auto/portfolio.json`，每 `portfolio_eval_every` 轮做阶段评估（E/V/J 加权打分），按阈值加码/维持/转向/止损；所有止损建议都要等待用户确认；`cpu-free` 统计本项目在跑计算进程；
- `ops/autoloop/lesson_mgr.py`（v3）：经验库（有效范式与避坑），写成知识库条目并入结果库 `lessons` 表，轮前召回 Top-5，对假设优先级做有界修正；
- `ops/autoloop/search_broker.py`（v3）：中途补充检索工单。缺省模式 B（委托简报，不联网）；模式 A 经本机 Firecrawl 命令行入口只读检索，须在 `project.json` 配 `mode=readonly_api`、`approved_by`（批准联网的决定 id）和 `cli`（入口路径）才放行；文献须过 7 字段核验才进 `literature/bib_verified.csv`；
- `ops/autoloop/ext_repo.py`（3.1，可选，缺省关闭）：外部代码仓适配与 `G-SCOPE-EXT` 门禁，见下节“外部代码仓（G-SCOPE-EXT）”；
- `ops/autoloop/tests/`（v3，随模块装进项目）：v3 单测、门禁回归与检索替身测试；在项目里进该目录运行 `<python> -m unittest discover -s . -p "test_*.py"`，维护模板时由 `tools/run_tests.py` 运行。

**联网口径**：模板默认不联网（`search_broker.mode=delegated_brief`，`approved_by`、`cli` 留空）。哪个项目要联网检索，由该项目自己记一条批准决定，把决定 id 填进 `approved_by`、本机 Firecrawl 命令行入口填进 `cli`，再把 `mode` 改成 `readonly_api`；三项缺一，`search_broker.py` 一律拒绝联网。

v3 对 v2 的增量（均向后兼容，没有 `portfolio.json` 时按 v2 行为跑）：假设加 `direction_id` 等可选字段与 `park-direction`；配额感知选批；`gate.py` 新增 `G-RES`（限流护栏与并行上限）、`G-PREREG`（复现容差依据、探索性指标、对照发散率），`G-TIME` 优先按 git 提交时间判先后，`G-NUM` 支持 `report_only` 与阈值可核检查；`repro_runner.py` 新增四种容差模式；脚本与复现子进程降为 BelowNormal 并限 BLAS 线程；结果库幂等补 4 张表。

## 固定预算短循环（可选，直接运行，不调用外部模型）

已有可测指标且只改一处时，按短循环说明使用同目录的 `fixed_round.py`。套件内的说明位于 `modules/autoloop/root/ops/autoloop/FIXED_ROUND.md`，安装后的项目内位于 `ops/autoloop/FIXED_ROUND.md`。先记录基线，再按相同入口和时限试新方案；持续保留失败和独立复验收据。原有调度器、门禁和默认行为不变。

## 外部代码仓（G-SCOPE-EXT，可选，缺省关闭）

给“要改的代码在另一个 git 仓库”的项目用。只有在 `project.json` 的 `modules.autoloop.config` 下写了 `external_repo`（且 `repo` 非空）才生效；未配置时不使用外部仓库，模板也不预置这个键。

```json
"external_repo": {
  "repo": "X:/DemoRepo",
  "base_ref": "main",
  "worktree_root": "X:/DemoRepo-wt",
  "branch_prefix": "auto/demo-",
  "scope_prefix": "ext:",
  "python": "",
  "tmp_root": "X:/DemoRepo-wt/_tmp",
  "env_prefix": "AUTOLOOP_EXT"
}
```

- 假设的 `write_scope` 里以 `ext:` 开头的条目指外部仓库内的相对路径，其余仍是项目内路径（G-SCOPE 只管后者）。
- 含 `ext:` 条目的分支，调度器在 `worktree_root` 下从 `base_ref` 新开专属 worktree 和分支（`worktree_root` 不能在外部仓库主工作区内），另核该工作区的写入权限；外部仓库主工作区不碰。
- 执行后跑 `G-SCOPE-EXT`：外部 worktree 相对基线的全部改动（已提交、未提交、未跟踪）必须落在 `ext:` 白名单内，否则整轮门禁不通过；外部主工作区 `git status` 前后有变化只告警。通过后在该分支本地提交，不推送、不合并；worktree 与分支保留供复现，登记在 `<产物目录>/ext_worktrees.jsonl`。
- 执行子进程拿到 `TMP`/`TEMP`（`tmp_root` 必须是纯英文路径）、`<env_prefix>_EXT_WORKTREE`，配了 `python` 时还有 `<env_prefix>_PYTHON`。

## 一句话装、卸

- 装 / 更新：`<python> ops/module.py install autoloop`（会自动先装依赖的 `kb`）。
- 卸：`<python> ops/module.py uninstall autoloop`。

## 用户说“自主迭代 N 小时”时，总控做什么

按以下 7 步走完再放手后台跑：

1. **确认模块与版本**：运行 `<python> ops/module.py status`，本套件对应 `kb 1.0.1` 和 `autoloop 3.1.0`。
2. **记下用户授权决定**：确认授权范围后用 `kb.py decide` 据实记入本次自主迭代的授权决定（写清时长 N 小时、研究范围、到期延长上限“不超过计划时长的 10% 且最多 4 小时，仅收口当前轮不开新题”），拿到决定编号 `d-...`。若跨库引用总控知识库的决定，在 `knowledge/kb-config.json` 配置 `external_decision_roots` 与 `living_docs`。
3. **定制总纲与初始真值**：
   - 把 `ops/autoloop/OUTLINE_TEMPLATE.md` 复制到 `<产物目录>/总纲.md`，补全研究范围、只读基础与资源上限；
   - （可选，推荐）用 `hyp_pool.py add` 写入初始候选假设到 `<产物目录>/hypotheses.jsonl`；
   - （可选，有预训练模型/缓存时必做）在 `<产物目录>/splits.json` 登记训练/验证/测试切分契约。
4. **先空跑核验（`--dry`）**：
   ```
   <python> -X utf8 ops/autoloop/auto_driver.py --hours <N> --artifacts <产物目录> --user-decision <d-...> --dry
   ```
   核对输出里的 `driver_version` 为 `3.1.0`，再核对计划时长、延长上限、预算（默认单脚本 15 分 / 单轮 90 分 / 并行 2 分支）、`_agy_host.json` 绝对路径、并行分支计划与命令预览无误，且不会真调 `agy`。
5. **启动循环**：先按[正式运行条件](#正式运行条件)独立核实授权、模型、工作区和审查服务。空跑通过后仍须提供正式参数。监督与执行每轮按 `hyp_pool.py` / `gate.py` / `results_db.py` / `repro_runner.py` 闭环运转，并调用 `kb.py agi-decide` / `agi-update` 留痕。
6. **巡检与停机**：
   - 巡检进度：读 `<产物目录>/状态.json`、`<产物目录>/_context_digest.md`、`<产物目录>/runs.jsonl`，或运行 `kb.py agi-query --run-id <run_id>`；
   - 人工提前停机：在 `<产物目录>/` 下新建名为 `STOP` 的空文件，调度脚本会在当前步骤结束后安全停机。
7. **转写作钩子收口**：若触发 `已达转写作门槛（待用户立项拍板）`，查看 `<产物目录>/paper_ready_hook.json`（二期装好 `paper` 模块后同步产出 `paper/PROPOSAL.md`），由用户拍板后再转入论文写作，调度器永不自动写稿。

## 调度脚本常用参数与配置项

以下配置可在 `project.json` 的 `modules.autoloop.config` 中预设，也可由命令行覆写：

| 参数 / 配置键 | 说明 | 缺省 |
|---|---|---|
| `--hours` | 计划运行时长（小时） | `12` |
| `--sup-model` / `supervisor_model` | 监督模型 | `由项目指定` |
| `--exe-model` / `executor_model` | 执行模型 | `由项目指定` |
| `--artifacts` / `artifacts_dir` | 产物目录（相对项目根或绝对路径） | `auto` |
| `--summary-file` / `summary_file` | 结论汇总文件名或相对路径（留空时新项目用 `结论汇总.md`，已有历史手写定稿时自动用 `试点结论汇总.md` 保留原稿） | `""`（自动决策） |
| `--round-max-min` / `round_max_min` | 执行单轮总上限（分钟） | `90` |
| `--script-max-min` / `script_max_min` | 单脚本计算上限（分钟） | `15` |
| `--probe-max-min` / `probe_max_min` | `--probe` 单种子探针上限（分钟） | `2` |
| `--max-branches` / `max_branches` | 受控并行分支上限（硬上限 `max_branches_hard_cap=3`） | `2` |
| `--cpu-threads` / `cpu_threads_total` | 并行分支均分的总 CPU 线程预算 | `2` |
| `--retro-every` / `retro_every` | 每隔几轮执行一次周期性复盘轮 | `4` |
| `--portfolio-eval-every` / `portfolio_eval_every` | v3：每隔几轮做一次方向组合评估（需 `<产物目录>/portfolio.json`） | `3` |
| `deep_retro_every` | v3：深度复盘间隔轮数（供总纲与监督参考） | `6` |
| `resource_guard` | v3：`cpu_procs_total` 并行进程上限（传给 `gate.py --cpu-total`）、`priority`、`guard_import_hint`、`gpu_lease_cmd`（项目有 GPU 租用脚本时填） | `2` / `BelowNormal` / `cpu_guard\|cpulimit\|throttle` / `""` |
| `search_broker` | v3：`mode`（`delegated_brief` 不联网；`readonly_api` 联网）、`approved_by`（批准联网的决定 id，空则拒绝联网）、`cli`（Firecrawl 命令行入口路径，模板留空）、`bib_ledger_path` | `delegated_brief` / `""` / `""` / `literature/bib_verified.csv` |
| `lessons` | v3：经验召回条数与优先级修正上下界 | `5` / `[-2.0, 1.5]` |
| `portfolio` | v3：台账文件名、E/V/J 权重与加码/维持/转向阈值 | `portfolio.json` / `0.45/0.25/0.30` / `7.0/5.0/3.5` |
| `--diminishing-patience` / `diminishing_patience` | 边际收益递减容忍非复盘轮数 | `2` |
| `--min-confirmed` / `min_confirmed_for_paper` | 转写作门槛所需已复现 `confirmed` 结论数 | `3` |
| `--no-repro-gate` / `repro_required_for_confirmed` | 结论升格 `confirmed` 前强制独立复现 | 开启（`true`） |
| `--disable-paper-hook` / `paper_hook` | 复盘后转写作钩子（预留对接二期 `ops/paper/paper_gate.py`） | 开启，`auto_draft: false` |
| `--sup-timeout-min` | 监督单次超时上限（分钟） | `90` |
| `--max-iters` | 最大轮数上限 | `999` |
| `--user-decision` | 授权依据的用户决定 `d-...`（可多次） | `[]` |
| `--dry` | 空跑模式：预览下一轮，会写入产物目录，不调用 `agy` | 关闭 |

## 旧项目对照与续跑

旧版的升级命令仅适用于对应年代的模板。当前套件不支持把旧工程原地升级到 3.1.0。先按套件 `legacy/MIGRATION.md` 在独立目录对照，原工程、已有材料和运行中的循环保持不动。

- v1 使用单分支 `iter_NN/` 布局。调度器按 `已完成轮数 + 1` 预览下一轮。需要假设池和切分契约时，分别核对 `hypotheses.jsonl` 与 `splits.json`。
- v2 新增结果库、假设池与复现检查，2.0.1 支持指定 `summary_file`。检查配置与实际汇总文件，保护已有手稿。
- v3.0 新增方向组合、检索和经验库。启用方向组合前核对 `portfolio.json`，联网检索须另有授权。3.1.0 才提供可选外部仓库配置，旧执行脚本如依赖特定的环境变量前缀，须核对 `external_repo.env_prefix`。

在已获准使用的当前版本工程中续跑时，先确认原循环已停、状态与成果已留底，再按上文空跑。核对 `driver_version` 为 `3.1.0`、轮次及目录正确，再逐项满足[正式运行条件](#正式运行条件)。空跑会更新状态文件，不能当成只读检查。

## 版本记录

- **3.1.0**（2026-12-08）：从一个试点项目回写外部代码仓适配与 `G-SCOPE-EXT` 门禁（`ext_repo.py`，缺省关闭，配了 `external_repo` 才生效）；环境变量前缀改为可配（`env_prefix`，缺省 `AUTOLOOP_EXT`），试点里的项目专有名与本机路径未写回。同时带回空跑留下的 `run_id` 不被正式运行沿用的修正。新增 `tests/test_ext_repo.py`。
- **3.0.0**（2026-12-07）：从一个试点项目的 v3 回写通用部分——方向组合与阶段评估（`portfolio_mgr.py`）、经验库与召回（`lesson_mgr.py`）、中途检索工单与 Firecrawl 只读检索（`search_broker.py`，缺省关闭）、配额感知选批、`G-RES`/`G-PREREG` 门禁、`G-TIME` 按提交时间、`G-NUM` 的 `report_only` 与阈值可核检查及正文取数守卫、复现四种容差模式、子进程降优先级与 BLAS 限线程、结果库 v3 表；新增 `tests/`。试点项目专有的 CPU 上限（6）、检索入口本机路径与批准记录、进程识别里的项目目录名未写回。

- **2.0.1**（2026-12-03）：修复实测发现的三处门禁与协作缺陷——① `gate.py` `G-SCOPE` 新增 8 类调度器运行时文件精确忽略列表（含 worktree 复制的 `_context_digest.md`）、`git status` 显式加 `-c core.quotepath=false` 杜绝中文路径八进制转义畸变，并修复相对 `iter_dir` 路径解析；② `auto_driver.py` `sync_branch_artifacts` 同步把 worktree 内新建的 `knowledge/agi-decisions/**` 按“仅补新文件、绝不覆盖已有”回拷主工作区；③ 汇总文件名支持通过 `--summary-file` 与 `project.json` `summary_file` 配置，检测到既有历史手写 `结论汇总.md` 时自动切至 `试点结论汇总.md` 保留原定稿。
- **2.0.0**（2026-12-03）：新增假设池与受控 worktree 并行（`hyp_pool.py`，默认 2 分支/硬上限 3）、SQLite 结构化结果库与定长摘要（`results_db.py`）、五道机械硬门禁（`gate.py`）、独立复现关卡（`repro_runner.py`，另一分支或另一种子）、预算/边际收益停机与二期转写作钩子；修复 `状态.json` 脏字段残留与审计编码容错；保持 v1.0 状态与目录完全兼容。
- **1.0.0**（2026-12-02）：初版，提供通用总纲模板、双模型串行调度、到期延长 10%/4h 收口、`--dry` 空跑与隐私审计。

## 正式运行条件

首次实跑和续跑都须重新核对以下条件。单独取消 `--dry` 不足以启动实跑。

- 监督和执行模型默认留空。用 `--sup-model`、`--exe-model` 或相应项目配置指定获准模型。确认受控 Google Antigravity 环境可用并开启远程监看，实跑禁止 `--no-remote-control`。
- 提供真实授权决定 `--user-decision` 和获批的 `--settings` 文件。宿主须独立检查命令、数据、各分支和外部工作区权限。配置引用和工具返回值均不能代替授权。
- 指定两个独立脚本，分别用于会话审计（`--audit-script`）及原始来源核验（`--source-review-script`）。填写 `--source-project`、`--source-target`、`--source-version`，每名作者分别登记一次 `--source-author`，`--source-reviewer` 必须是独立非作者。
- 空跑可用占位模型，仍会初始化或更新结果库、写入 `_agy_host.json`、状态和运行记录。禁止将演练模板或预览文件用作正式配置。运行预算按项目另核。评估分数仅供判断，止损建议均待批准。

## Restricted host boundary

执行适配与模型来源采用显式允许集合；未注册的来源不能进入执行或独审，不自动替换模型。同族独审仍拒绝。模型配置保持显式提供，未配置不进入真实执行。Google Antigravity、Codex、DSH 等受支持宿主的原授权与权限条件不因此扩大或撤销；其他限制见根许可。
