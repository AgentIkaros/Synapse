# 通用关系图

从含 `atlas.py` 的 `atlas/` 目录运行。随附示例使用虚构材料和 `example.invalid` 占位域名，不含现实引文。输入及输出路径应使用规范绝对路径，或不含 `..` 的当前目录相对路径，避免链接和目录联接。将下例的 `<页面目录>` 和 `<图片目录>` 分别替换为套件外两个获准的新目录，父目录须已存在。只读时仅运行第一条校验命令。

```text
python -I -B -X utf8 atlas.py examples/03-概念.json
python -I -B -X utf8 atlas.py examples/03-概念.json "<页面目录>"
node render.cjs "<页面目录>/index.html" "<图片目录>"
```

第二条校验结构、来源、端点、重复项和覆盖范围，生成 `index.html`、`atlas.json` 和 `references.csv`。离线页面提供检索、选择、拖动、缩放、明细与短签。第三条为可选导图，需要本机 Node.js、Playwright Core 与 Edge。首图文件沿用兼容名称 `01_圆点总览.png`，实际以矩形显示节点，非根节点显示编号。`02_原位短签.png` 显示短签，`positions.json` 记录两种状态的节点位置。包中不含个人样图和布局。

## 完整套件的可选检查

完整源码的 `atlas/` 目录还提供 `ci/`。初始化骨架和含关系图工具的最小工单只带生成所需的 6 件文件，包括一个示例，不提供这些检查脚本。

- `python -I -B -X utf8 ci/check.py` 校验 5 个主题和 15 个反例。
- `python -I -B -X utf8 ci/build.py "<批量输出目录>"` 逐主题创建独立页面目录，输出根须为全新路径，同样不要含 `..`。
- `node ci/visual.cjs` 检查完整套件随附的 `index.html` 两种视图。导出图片后可用 `python -I -B -X utf8 ci/pixels.py "<图片目录>"` 核对两图有差异、尺寸相同、节点位置一致。检查不评定用户设计或原专用外观。
