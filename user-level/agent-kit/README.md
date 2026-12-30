# 显式项目材料目录

本目录提供总控、执行、独立核验和派发指引的普通 Markdown 参考材料。它不定义运行时、模型或专用输出格式，不自动安装、调用或导入任何宿主。材料清单采用 synapse-material-catalog/1，与宿主事件协议分开。

只向明确指定的新空目标导出 `.synapse/agent-kit/`。已存在的目标仅在所有路径、清单 schema 和内容都符合本套件允许清单时核对；未知、混合或修改过的目标拒绝覆盖，不自动迁移。绝不默认读写 home、用户全局设置或真实项目配置。

目标选择为 host、codex、dsh 或 all，均只导出材料。独立供应商与服务的使用仍按各自权限和规则核实；本目录不替它们授权。

```text
python -I -B install.py --project-root NEW_EMPTY_TARGET --target host --dry-run
python -I -B install.py --project-root NEW_EMPTY_TARGET --target host
python -I -B install.py --project-root EXPORTED_TARGET --target host --check
```

`--dry-run` 只预览导出计划，空目录可返回 0。`--check` 只核对，不写入。退出码 0 表示所选材料、三份许可与归属文件和清单全部存在并一致，1 表示缺件或目标仍为空，2 表示内容不同或拒绝核对。缺件与内容不同并存时返回 2。核对通过仅说明材料一致，不能证明已安装或启动宿主。

导出目录 `.synapse/agent-kit/licenses/synapse/` 保留三份文件，即 `LICENSE`、`docs/LICENSE.zh-CN.md` 和 `docs/THIRD-PARTY.md`。使用限制见英文许可第 10 条。材料保留范围、隐私、同版证据、非作者核验、实测与未核项要求。文本不授予执行、写入或发布权限。
