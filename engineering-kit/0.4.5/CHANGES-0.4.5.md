# 工程套件 0.4.5 · 中性宿主发行

通用制单、独审、来源复核、断线回执、科研演练与图形功能保留。宿主配置由项目模块管理器按 `synapse-host-config/1` 生成。

`activate.py plan ROOT` 只给启用计划，`status ROOT` 只读状态。`neutral-enable ROOT`/`enable ROOT` 与 `neutral-rollback ROOT`/`rollback ROOT` 默认也只给计划；审阅目标和变化后，使用同一操作加 `--apply PLAN_KEY` 才写入。计划过期、原件冲突、链接、未知宿主格式一律拒绝。既有旧安装不自动迁移。模板占位仅支持只读 plan；实际启用/撤回要求真实绝对 project_root。

中性启用创建 `ops/native_kit.py` 和版本化入口绑定，按当前获准包的本地原生入口执行；快照记录本轮安装字节和先前缺省状态，不复制或遍历研究数据。因此这是入口的版本快照，不是整个数据集的自包含副本。原包位置或入口字节变化时须重新核对。撤回只处理本轮自建且仍匹配的文件，保留快照；不覆盖用户已有入口或许可。

启用时会在项目的 `licenses/synapse/` 下补齐 `LICENSE`、`docs/LICENSE.zh-CN.md` 和 `docs/THIRD-PARTY.md`。同路径已有不同内容时先报冲突。旧快照请用原版处理。首次新建推荐按[三步本地启动](../../docs/GUIDE.md#3-步本地启动)使用 Python 和 `--no-git`。另有 `tools/new_project.ps1` 和 [kit 独立离线入口](kit/README.md)。
