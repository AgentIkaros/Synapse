# 可选模块 release：单一数源（发布包）

## 干什么、什么时候需要

项目里有一个“出数”的计算程序（仿真、模型、数据处理），下游有文档、表格、图、别的脚本都要用这些数，而且数会一版一版地变。这种项目装它。

不装的后果通常是：同一个数在五六个地方各有一份，换一次版要人工搬、人工核对，最后总有一处是旧的。装了以后：
- 程序每次定稿产出一个带编号的发布包（值、单位、显示位数、来源，加输入文件和代码版本的指纹）；
- 下游只读发布包：文档用宏 `\V{键}`，表格用 `export --format csv`，脚本用 `get <键>`；
- 扫描器把文档里的旧数、和现行值不符的数按“文件:行”列出来，代替人工逐章核对。

只写文字、没有会变的数的项目用不着它。

## 一句话装、卸

- 装：对智能体说“给本项目装 release 模块”。它运行 `<python> ops/module.py install release`。
- 卸：说“卸掉 release 模块”。它运行 `<python> ops/module.py uninstall release`；已经发的包（`releases/`）不动。

## 装进项目后多了什么

- `modules/release/RULES.md`：数只从发布包来的规则；`AGENTS.md` 多一行指针。
- `modules/release/tools/release.py`：`make`、`list`、`current`、`show`、`get`、`diff`、`export`、`scan`。
- `modules/release/tools/table_to_values.py`：适配器样板，把“编号 / 值 / 单位”表转成值文件，带显示位数和单位换算规则。
- `project.json` 多一项 `modules.release.config`：`releases_dir`（缺省 `releases`）、`scan_globs`（缺省所有 `.tex`）、`units`（补充单位表：`{"单位": ["量纲", 换算到基准单位的系数]}`，常用的国际单位已经内置）。
- 豁免表 `<releases_dir>/allow.csv`（`file,value,unit,note`；`file` 留空表示所有文件），用 `scan --draft-allow` 出草稿。
- 发过包以后：`releases/<编号>/values.json、manifest.json、retired.json` 和 `releases/CURRENT`。

## 接入步骤

1. **定键名**：每个要往下游传的量起一个稳定的键（字母、数字、短横线，如 `mass-total`、`T3-002`），以后不改名。
2. **让计算程序写值文件**（已经有一张“编号 / 值 / 单位”的表，就用适配器样板转：`table_to_values.py --table <表.csv> --out values.csv --id-col <编号列> --value-col <值列> --unit-col <单位列>`；要换单位显示的加 `--display`，有上一版的表加 `--previous` 和 `--history-out`，发包时 `--retired-extra` 带上，第一次发包就能查旧数）：定稿运行最后写一个 `values.json`：
   ```
   {"mass-total": {"value": 1234.5, "unit": "kg", "fmt": ".1f", "source": "run <运行编号>", "label": "总质量"}}
   ```
   或 CSV，表头 `key,value,unit,fmt,source,label`。`fmt` 决定显示几位（`.2f` 显示 42.80）；`label` 是文档里通常怎么称呼它，扫描“和现行值不符”时用。
3. **发第一个包**：
   ```
   <python> modules/release/tools/release.py make --id R01 --values <值文件> --inputs <输入表> <改动表> --note "第一次定稿"
   ```
   能读取项目当前的 Git 提交时，`manifest.json` 会记录提交号。仅执行 `git init` 不会产生提交，一句话配置默认不建 Git 仓库。
4. **文档接上宏**：`release.py export --format tex --out <文档目录>/values.tex`，导言区 `\input{values}`，新写的段落用 `\V{mass-total}`。旧段落不强制改，交给扫描。
5. **配扫描**：`release.py scan` 跑一次，看结果像不像样；误报的行写 `numscan:ok`，或 `scan --strict --draft-allow releases/allow_draft.csv` 出豁免草稿，人核过再并进 `releases/allow.csv`。读共享稿某个提交：`scan --repo <clone> --rev origin/main`。
6. 装了 `overleaf` 模块的，可以在它的配置里把 `prepush` 设成 `build,scan`，推送前自动跑编译检查和旧数扫描。

## 常见问题

- **发错了**：发布包不改。修好值文件，发一个新编号；`diff` 能看出两版差在哪。
- **扫描报一堆误报**：常见于年份、章节号、图号。章节号和引用（`\ref`、`\label`、`\cite`）、图宽这类长度参数已经跳过；剩下的登记豁免表，或在那一行写 `numscan:ok`，或缩小 `scan_globs`。
- **推送被旧数拦住，但那处不是我改的**：用 `--baseline` 跑（overleaf 模块的推前检查已经这样做），远端现稿里原来就有的只提示不拦。
- **单位认不出**：在 `units` 里补，比如 `ops/module.py config release` 不好写字典，直接编辑 `project.json`：`"units": {"kt": ["speed", 0.514444]}`。
- **宏显示成 ??键**：values.tex 里没有这个键。键名写错了，或者要先 `export` 一次新版。
- **同一个量显示位数不一样**：改值文件里的 `fmt`，重新发包、重新 export。
- **下游脚本还写死着数**：改成 `release.py get <键>` 或读 `export --format json` 的结果；扫描器能帮您找出脚本里的旧数（把脚本路径传给 `scan`）。
