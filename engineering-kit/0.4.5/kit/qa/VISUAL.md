# 离线图像回归

这是 Windows 上的可选质检工具。模板的 Python CLI 可独立运行。仅对本地可信、静态、自包含的出图页使用。

## 运行

在发行根下的 `engineering-kit/0.4.5/kit/` 打开终端，确认此处有 `kit.py` 和 `qa/visual.cjs`。先按[工作图示例](../blueprint/README.md)分别生成两份自包含页面。将命令中的 `<figures>` 换成这两个项目输出目录的共同上级绝对路径，下级目录名应为 `refactor` 和 `catalog`。将 `<run-001>`、`<run-002>` 和 `<locked-images>` 换成获准的外部绝对路径。不要在只读套件中创建目录。

当前进程的 `PLAYWRIGHT_CORE` 应为已安装的 playwright-core 包目录绝对路径，`EDGE_BIN` 应为现有 Edge 可执行文件绝对路径。脚本只读系统字体 `%WINDIR%/Fonts/NotoSansSC-VF.ttf`，要求 SHA-256 为 `763146584cf0710223441356b4395e279021b0806c196614377a7a0174ae074a`。工具不安装软件或复制字体。

```text
node qa/visual.cjs "<figures>" "<run-001>"
node qa/visual.cjs "<figures>" "<run-002>" "<locked-images>"
```

第一条录制候选。第二条读取由评审者另行锁定的 8 张对照图。每次都要指定尚不存在的新输出目录，父目录须已存在，输出须与对照目录分开。脚本不更新对照，首次录制和对照通过均保留 `approved: false`。对照目录的来源、只读保护和批准记录由评审者单独维护。

## 输入与检查

- 输入为 `figures/refactor/index.html` 和 `figures/catalog/index.html`。每页放四个内联 SVG 根，各自标注 `data-layout="desktop|mobile"` 和 `data-theme="light|dark"` 中的单个值。宽度及配色由媒体查询选择，只显示对应一张。可见图从页面左上角开始，填满宽度，高度固定且不随视口高度变化，最高 30000 CSS 像素。
- 每张图使用横排、从左向右、单行纯文字的 SVG text，保持浏览器默认空白折叠。禁用页面脚本与服务工作线程。无头 Edge 在离线上下文中只接收内存提供的一次主文档，请求其他资源会被拦截并记为失败。不要依赖外链、外部样式表或脚本渲染。
- 逐项以 1320 或 390 CSS 像素、亮或暗配色、设备像素比 1 进行两次独立上下文整页截图。第一遍写入 `<refactor|catalog>-<desktop|mobile>-<light|dark>.png`，第二遍留在内存逐字节比对。指定对照时也逐字节比对同名文件，包含 PNG 编码差异。
- 通过 CDP 逐个检查可见图的 text 节点实际使用的字体及字形计数，只接受系统 Noto Sans SC。按屏幕变换计算字号，最低 12 CSS 像素。用 Canvas 字墨包围框和 SVG 起笔坐标估算图外溢出与文字互撞，容差 0.01 CSS 像素。索引从当前可见 SVG 的第 1 个 text 算起。普通排版框包含行间留白，其重叠只记录为 `layoutOverlaps`，字墨框重叠 `inkOverlaps` 会使检查失败。
- 几何检查不推断卡片边界、路径遮挡、对比度或内容是否正确。特殊文字变形、裁剪和描边需要目检。390 宽来自桌面浏览器视口，手机实机未覆盖。

## 读回结果

成功退出码为 0。新目录内的 `receipt.json` 记录工具版本、输入和脚本指纹、系统字体指纹、两遍 PNG 指纹及实测结果。查看 `captures[].passes[].errors` 定位单次检查问题，查看 `captures[].errors` 定位重复截图或对照差异。字体、输入、对照缺失或不符，资源请求、图像漂移或执行异常均返回非零。参数错误、目录已存在或无法创建时直接非零退出，不覆盖旧回执。

发生漂移时，先比对版本、输入和字体，再查看具体 PNG。保留原锁定图，另开新目录复测。
