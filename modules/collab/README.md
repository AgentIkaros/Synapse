# 可选模块 collab：多人协作 / 云端共享区

## 干什么、什么时候需要

项目里有一部分东西要放进别人也看得到的地方（团队共享文件夹、云盘、共享仓库），才需要它。个人项目不用装。

装上以后，项目分成两个区：个人区（项目根，在本机）照旧；协作区（一个独立目录）只放正式内容。工具会：
- 记决定时要求写正式表述，原话、语境、提示词只存本机私有目录；
- 往协作区写东西前检查口语、原话字段、本机路径、邮箱，查不过就拒绝；
- 经工具写进协作区的文件记协作日志，`kb.py scan` 找出没经工具的改动（来源未知）；
- 派活前检查加一项：任务书里不许带原话。

## 一句话装、卸

- 装：对智能体说“给本项目装 collab 模块”。它运行 `<python> ops/module.py install collab`。
- 卸：说“卸掉 collab 模块”。它运行 `<python> ops/module.py uninstall collab`。协作区目录和私有目录都留着，不删。
- 新建项目时也可以 `tools/new_project.ps1 ... -Collab -CollabDir "<协作区目录>"`（兼容旧参数，内部就是装这个模块）。
- 以前用旧方式开的协作（`project.json` 里有 `collab.enabled: true`）算作已装；运行一次 `install collab`，旧配置会搬进模块。

## 装进项目后多了什么

- `modules/collab/RULES.md`：协作区规则；`AGENTS.md` 多一行“装了 collab 模块就读它”。
- `modules/collab/tools/setup.py`：装卸时建协作区目录和私有目录。
- `project.json` 多一项 `modules.collab`：`dir`（协作区目录）、`private_dir`（本机私有目录）、`member`（成员名）、`allow_marker`、`extra_path_patterns`。
- 协作区目录里一份 `README.md`，之后工具会在里面写 `log/`。

## 接入步骤

1. **指定协作区目录**：协作区就是团队共享文件夹或云盘里的一个目录，例如 `<云盘根>/<团队文件夹>/<项目名>`。
   ```
   <python> ops/module.py config collab dir="<协作区目录>"
   ```
   不指定就是项目根下的 `collab/`。
2. **本机私有目录**：放原话和语境，必须在本机、不在任何云同步目录里、不在协作区里。缺省 `knowledge/_private`（在个人区）。项目根本身就在云盘里的，改到本机别处：
   ```
   <python> ops/module.py config collab private_dir="<本机目录>"
   ```
   也可以每台电脑设环境变量 `KB_PRIVATE_DIR`。
3. **注册成员名**：填写您在协作日志中使用的名字。写短名字（字母、数字、点、下划线、短横线），一人一个：
   ```
   <python> ops/module.py config collab member=<短名字>
   ```
   临时用别的名字：命令前设环境变量 `AGENT_NAME`，或 `kb.py --as <名字>`。人自己运行命令时加 `--human`。
4. **验证上云检查生效**：
   ```
   <python> ops/selfcheck.py
   <python> knowledge/tools/kb.py cloudcheck <协作区目录>/README.md
   ```
   自检应报“模块：好”“协作区：就绪”。再写一个带“用户原话：……”的测试文件放进协作区跑 `cloudcheck`，应被查出来；看完删掉它。
5. **建扫描快照**：`<python> knowledge/tools/kb.py scan`，第一次只建快照。以后定期跑。
6. 项目里已有原话写在记录里的旧决定：`kb.py migrate-private --dry-run` 看清单，再去掉 `--dry-run` 跑。

## 常见问题

- **记决定被拒，说必须写 --statement**：装了这个模块，正式表述和数值范围必填；原话照样用 `--quote` 给，它只进私有目录。
- **CLOUD_REFUSED**：要写进协作区的文字里有口语、原话、本机路径或邮箱。照提示改成书面转述、相对路径；确需保留的逐字摘录，在那一行加 `cloudsafe:ok`。
- **PRIVATE_DIR_BAD**：私有目录落在云同步目录或协作区里了，按接入第 2 步改。
- **scan 报一堆来源未知**：别人在网页上或手动改了协作区。查清是谁改的，用 `kb.py log-add <文件> --what "<改了什么>"` 补登；整批确认没问题的，可以只补登一次再重新 `scan`。
- **几个人同时改同一个文件**：协作区不加锁。约定好每个文件由谁写；要严格互斥的文档（比如在线协作的 LaTeX 稿），另装 `overleaf` 模块，它有写锁。
