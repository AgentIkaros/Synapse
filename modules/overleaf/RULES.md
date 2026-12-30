# 可选模块 overleaf：在线协作 LaTeX 文档（通过 git 同步）

装了这个模块的项目，改共享的 LaTeX 文档（别人也在改、靠 git 同步的那份）时照下面做。工具是 `modules/overleaf/tools/shared_doc.py`，用 `{{PYTHON}}` 跑；配置在 `project.json` 的 `modules.overleaf.config`（远端地址、本机 clone、主文件、编译命令、备份目录）。动手前先跑一次 `shared_doc.py check`，还差什么它会说；缺的接入信息向用户要，不猜。凭据不写进任何文件和地址，交给系统凭据管理器。

## 规则

1. **同一时间只允许一条写入线**。动手前 `shared_doc.py prepare --who <线名>`：它拿写锁、fetch、用 `git archive` 整包备份并记下 commit（回退办法写在备份旁的同名 `.md`），再开一个独立 worktree。锁在别人手里就停下，等对方放锁。原因：两条线同时推，一定有一条的改动被冲掉。
2. **只在独立 worktree 里改**。不在本机 clone 的工作区里改，不碰别人在那里未提交的改动，不 `git stash`、不 `git reset --hard`。原因：clone 里可能有用户自己没提交的东西。
3. **LaTeX 用文件写入工具改**（编辑器、Write/Edit 工具），不用 heredoc、echo、sed 拼。原因：反斜杠在 shell 里是转义符，`\n`、`\t`、`\a` 会被吃掉，文档里混进坏字节。
4. **推送只用** `shared_doc.py push --who <线名> --worktree <目录>`。它推前再 fetch；远端有新提交，就把你的提交重放到新稿上（相当于 cherry-pick），最多重试 3 次；从不 force。冲突就停下（退出码 2），去看冲突的那部分是谁改的，问清楚再改。推完 `lock release --who <线名>`。
5. **页数、版面以本地编译为准**。导言区 `\usepackage{pagecheck}`（文件在 `modules/overleaf/tools/pagecheck.sty`，复制到文档目录，或加进搜索路径），正文开头写 `\bodystart`、结尾写 `\bodyend`，编译两遍，再 `shared_doc.py pages --aux <主文件>.aux`：报正文起止印刷页、最后一页占比、每章页数。没编译的数一律标“未编译”，不估。
6. **编译缺宏包时用空壳顶替，不自动下载**：`shared_doc.py stub --log <主文件>.log`，它写空壳 `.sty` 并告诉你怎么加搜索路径。空壳只为看版面，不提交进共享文档；用了空壳的页数结果要注明。缺文档类（`.cls`）顶替不了，停下告诉用户。
7. **截止前冻结**：知道截止时间就 `shared_doc.py freeze set --deadline <时间> --worktree <目录>`，它记下候选提交。截止后 `push` 会拒绝（退出码 4）；确需再推，先问用户。
8. **别人写的章节、图默认不动**；要动先问。删减类改动给上限，到上限就停。登记了章节所有权（`owners`）的，`push` 会拒绝改别人名下的文件。
9. **一条命令编译检查**：`shared_doc.py build --rev <提交>` 先把那个提交导出到 `ops/shared-doc/builds/`，正文起止标记只加在导出副本里（配 `markers`），再跑登记的编译命令，报总页数、每章页数、页数预算（`page_budget`）超没超、未定义引用、缺宏包、溢出框，结果写进 `ops/shared-doc/build_report.json`。配了 `prepush` 的，`push` 前自动跑（`build` 编译这次要推的提交；装了 release 模块还可以加 `scan`：先扫远端现稿当基线，只拦这次新增的旧数，原来就有的只提示），不过就不推。
10. **本地编译不下载、不抢资源**：MiKTeX 用 `tools/compile_miktex.cmd`（低优先级、`-disable-installer`、空壳宏包用 `-include-directory` 引入、跑三遍）；TeX Live 由 `build` 自动设 `TEXINPUTS`。

## 常用命令

```
{{PYTHON}} modules/overleaf/tools/shared_doc.py check
{{PYTHON}} modules/overleaf/tools/shared_doc.py prepare --who <线名>
{{PYTHON}} modules/overleaf/tools/shared_doc.py push --who <线名> --worktree <目录>
{{PYTHON}} modules/overleaf/tools/shared_doc.py lock status
{{PYTHON}} modules/overleaf/tools/shared_doc.py build --rev HEAD --repo <worktree>
{{PYTHON}} modules/overleaf/tools/shared_doc.py pages --aux <主文件>.aux
{{PYTHON}} modules/overleaf/tools/shared_doc.py stub --log <主文件>.log
{{PYTHON}} modules/overleaf/tools/shared_doc.py freeze set --deadline 2026-12-01T09:00Z
```
