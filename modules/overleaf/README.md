# 可选模块 overleaf：在线协作 LaTeX 文档（通过 git 同步）

## 干什么、什么时候需要

文档放在 Overleaf 这类在线 LaTeX 编辑器里、几个人一起改，又想让智能体帮忙改的时候装。它让改动走 git，防止互相冲掉：
- 同一时间只允许一条写入线（写锁）；
- 只在独立的 git worktree 里改，不改动您本机 clone 里尚未提交的内容；
- 改之前先 fetch，再用 `git archive` 整包备份并记下 commit，附回退说明；
- 推送前再 fetch，远端有新提交就把改动重放到新稿上，最多 3 次；从不 force，冲突就停；
- 页数、版面只认本地编译结果：报正文起止印刷页、最后一页占比、每章页数；
- 编译缺宏包时写空壳顶替，不自动下载；
- 截止前冻结，记下候选提交，截止后拒绝推送；
- 一条命令编译检查（页数、页数预算、未定义引用、缺宏包），可以设成推送前必过；
- 章节所有权：每个文件登记归哪条线，改了别人名下的就不推；
- 每次推送记一行（commit、文件、依据的决定 id、检查结果）；备份可以用本机 git 标签代替整包 zip，省空间。

只是自己写、不和别人同时改的文档，用不着它。

## 一句话装、卸

- 装：对智能体说“给本项目装 overleaf 模块”。它运行 `<python> ops/module.py install overleaf`。
- 卸：说“卸掉 overleaf 模块”。它运行 `<python> ops/module.py uninstall overleaf`，模块文件挪进 `modules/_removed/`，不删；您的 clone、worktree、备份都不动。
- 新建项目时也可以 `tools/new_project.ps1 ... -Modules overleaf`。

## 装进项目后多了什么

- `modules/overleaf/RULES.md`：改共享文档时的规则；`AGENTS.md` 多一行“装了 overleaf 模块就读它”。
- `modules/overleaf/tools/shared_doc.py`：`check`、`prepare`、`push`、`lock`、`freeze`、`pages`、`stub` 几个命令。
- `modules/overleaf/tools/pagecheck.sty`：页数检查用的正文起止标记。
- `modules/overleaf/tools/compile_miktex.cmd`：MiKTeX 编译样板（低优先级、不自动下载、空壳宏包、跑三遍）。
- `project.json` 多一项 `modules.overleaf.config`（见接入第 4 步）。
- 用起来以后，项目里会有 `ops/shared-doc/`：写锁、状态、备份、worktree、空壳宏包。

装的时候接入信息不全也没关系：先装好，配置里留空，开工自检会报“overleaf 模块已装，还差：……”。

## 接入步骤（把一个在线文档接进来）

下面 `<…>` 都换成您的实际值。

1. **在 Overleaf 打开 Git 集成**：打开文档 → 左上角菜单 → “同步”一栏里的 Git → 复制给出的 git 地址，形如 `https://git.overleaf.com/<项目 ID>`。这个功能要账号有 Git 集成权限。
2. **拿令牌**：Overleaf 账号设置 → Git 集成 → 生成一个令牌。令牌就是密码：
   - 不写进任何文件、不写进 git 地址、不发给智能体；
   - 交给系统凭据管理器保存（Windows 装 Git 时自带 Git Credential Manager；第一次 clone 时会弹窗，用户名填 `git`，密码填令牌）；
   - 智能体需要知道凭据在哪时，只给“凭据在系统凭据管理器里”这句话，或一个文件路径，不给内容。
3. **本地 clone**：clone 到本机一个**不在云同步目录里**的地方，例如 `<本机工作目录>/<文档名>`：
   ```
   git clone https://git.overleaf.com/<项目 ID> "<本机工作目录>/<文档名>"
   ```
   这个 clone 是您自己的；智能体只在它的 `.git` 里加 worktree 和分支，不碰它的工作区。worktree 缺省放项目里的 `ops/shared-doc/worktrees/<线名>`，要放别处改 `worktree_root`。
4. **在 `project.json` 登记**（一条命令填完）：
   ```
   <python> ops/module.py config overleaf remote_url=https://git.overleaf.com/<项目 ID> repo="<本机工作目录>/<文档名>" main_file=main.tex compile_cmd="latexmk -pdf main.tex"
   ```
   其余可选：`branch`（远端分支，缺省 `master`）、`backup_dir`（备份目录，缺省 `ops/shared-doc/backups`）、`backup_mode`（`zip` 或 `tag`）、`worktree_root`、`retries`（缺省 3）、`lock_stale_hours`（缺省 6）、`build_timeout_s`（缺省 600）。
   页数预算、章节所有权、推送前检查这三项是字典或列表，直接编辑 `project.json` 的 `modules.overleaf.config`：
   ```
   "page_budget": {"body": 40, "引言": 4},
   "owners": {"chapters/03-*.tex": "line-a", "chapters/05-*.tex": "<成员或线名>"},
   "prepush": ["build"]
   ```
5. **首次自检**：
   ```
   <python> modules/overleaf/tools/shared_doc.py check --remote-test
   <python> ops/selfcheck.py
   ```
   第一条逐项报 git、远端地址、clone、git 身份、主文件、编译命令、备份目录、写锁；`--remote-test` 再试一次连远端。第二条应报“模块：好”。
6. **git 身份**：推送时要在新稿上重放您的提交，clone 里必须有身份。没配的话：
   ```
   git -C "<本机工作目录>/<文档名>" config user.name "<名字>"
   git -C "<本机工作目录>/<文档名>" config user.email "<邮箱>"
   ```
   只配在这个 clone 里，不用改全局。
7. **编译命令**：MiKTeX 用模块带的样板：
   ```
   <python> ops/module.py config overleaf compile_cmd="\"<项目根>/modules/overleaf/tools/compile_miktex.cmd\" xelatex main.tex"
   ```
   TeX Live 可以直接 `latexmk -pdf main.tex`（`build` 会自动把空壳宏包目录加进 `TEXINPUTS`）。用参考文献的在样板里加 bibtex 或 biber 一行。
8. **页数检查**（可选）：把 `modules/overleaf/tools/pagecheck.sty` 放进文档目录（或加进 TeX 搜索路径），导言区 `\usepackage{pagecheck}`，正文开头写 `\bodystart`、结尾写 `\bodyend`，本地编译两遍，再
   ```
   <python> modules/overleaf/tools/shared_doc.py pages --aux <主文件>.aux
   ```
   不想改共享文档的，用 `build --rev <提交>`：它在导出副本里自动加 `\usepackage{pagecheck}` 和起止标记，位置按 `markers` 配置的正则，例如在 `project.json` 的 `modules.overleaf.config` 里写
   ```
   "markers": {"start_before": "^\\\\input\\{chapters/01", "end_after": "^\\\\input\\{chapters/09"}
   ```

## 常见问题

- **推送被拒（rejected / non-fast-forward）**：别人刚推过。`push` 会自己 fetch 再重放，最多 3 次；还不行（退出码 3），说明远端一直在变，等一会儿再推。不要 force。
- **退出码 2，说有冲突**：您修改的部分也被别人改过。工具已经退回、没推。去 worktree 里看是哪几处，问清楚改那部分的人，再改再推。
- **并发改动**：网页上的人随时可能在改。智能体这边靠写锁保证同时只有一条线在推；网页上的改动靠推前 fetch 和重放接住。大改动前在群里说一声更稳。
- **写锁被占着**：`lock status` 看是谁、什么时候拿的。那条线确实不写了，再 `lock acquire --who <你> --steal`。
- **编译缺宏包**：`shared_doc.py stub --log <主文件>.log` 写空壳 `.sty` 到 `ops/shared-doc/stubs/`；用 `build` 编译会自动带上（TeX Live 靠 `TEXINPUTS`，MiKTeX 靠样板里的 `-include-directory`，MiKTeX 不认 `TEXINPUTS`）。空壳只为看版面，不提交；用了空壳的页数结果要注明。缺文档类（`.cls`）顶替不了，要装上真的。
- **推送时提示“原来就有”的旧数**：远端现稿里本来就有，不会阻止您推送；顺手改掉更好，或登记进 release 模块的豁免表。
- **推送时重放失败、说 Please tell me who you are**：clone 里没配 git 身份，照接入第 6 步配。
- **推送前检查没过（退出码 5）**：看 `ops/shared-doc/build_report.json` 或报错里列的项：超页、未定义引用、改了别人名下的文件、旧数扫描命中。修好再推；确实要临时放开，问过用户再改配置。
- **截止后还想推**：`freeze status` 看截止时间；确实要推，问过用户再 `freeze clear`。
- **clone 或推送时反复要密码**：凭据管理器没存上。重新 clone 一次让它弹窗，或检查 `git config --global credential.helper`。不要把令牌写进地址。
