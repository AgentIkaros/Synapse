# 可选模块 release：单一数源（发布包）

装了这个模块的项目，数只有一个来源：发布包。工具 `modules/release/tools/release.py`，用 `{{PYTHON}}` 跑；配置在 `project.json` 的 `modules.release.config`。

## 规则

1. **数只从发布包来**。计算程序定稿运行后，用 `release.py make --id <编号> --values <值文件> --inputs <输入文件...>` 发一个新包。文档、表格、图、脚本要用数，一律读发布包（`release.py get <键>`、`export`），不从运行目录、聊天记录或别的文档里抄。原因：数一有两个来源，就会对不上，最后要人工逐个核对。
2. **发布包不改**。发错了就发一个新编号，旧的留着当沿革。现行编号在 `<releases_dir>/CURRENT`。
3. **文档里的关键数用宏**：`release.py export --format tex --out <文档目录>/values.tex`，文档里 `\input{values}`，写 `\V{键}`（数和单位）或 `\Vn{键}`（只有数）。换版只重新 export，不手改数。只改数的写法，不改正文措辞。
4. **还没用宏的字面数，交给扫描**：`release.py scan`（缺省扫 `scan_globs`）认单位并换算（kg 和 t、mm 和 m……），按文中写的位数四舍五入后比对，报“旧值”“和现行值不符”；加 `--strict` 再报带单位却对不上任何现行值的数。推送或交付前跑一次，按“文件:行”改。确实不是这个量的，在那一行写 `numscan:ok`，或登记进豁免表 `<releases_dir>/allow.csv`（`--draft-allow` 先出草稿，人核过再并进去）。
   读共享稿用 `--repo <clone> --rev <提交>`，不碰工作区；加 `--baseline <远端现稿提交>` 只把这次新增的旧数算问题，原来就有的只提示。
5. **回报里写发布编号**：用到数的任务，回报写“依据发布包 <编号>”。换了版的，写 `release.py diff <旧> <新>` 的结论。
6. **说一个数从哪来**：`release.py show --key <键>` 给来源，`manifest.json` 给输入文件的 sha 和 git commit。

## 常用命令

```
{{PYTHON}} modules/release/tools/release.py make --id R01 --values out/values.json --inputs inputs/params.csv --note 第一次定稿
{{PYTHON}} modules/release/tools/release.py current
{{PYTHON}} modules/release/tools/release.py get <键>
{{PYTHON}} modules/release/tools/release.py diff R01 R02
{{PYTHON}} modules/release/tools/release.py export --format tex --out docs/values.tex
{{PYTHON}} modules/release/tools/release.py scan docs/**/*.tex
```
