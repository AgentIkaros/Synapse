# Synapse UI

离线 Bootstrap 5.3.3 CSS 组件示例与小型输入适配器。模块名称仍为 `uiux`，保留原模块装卸和质检命令入口。此目录是完整模块目录；安装时放到项目的 `modules/uiux/`，通过项目原有 `ops/module.py install uiux` / `uninstall uiux` 管理。新项目也可经脚手架显式选择 uiux。模块没有 setup 脚本，不自动启动服务、安装依赖或修改用户数据。

## 使用

直接打开 `demo/index.html`。样式来自本地 `vendor/bootstrap.min.css`，许可位于 `vendor/LICENSE`。没有 CDN、字体下载、Bootstrap JavaScript 或打包步骤。`composer.js` 是本模块自有的无依赖适配器，只负责主题切换及本地文字预览。

页面先加载 Bootstrap，再加载 `css/ux.css`；后者通过相对路径引入 `tokens.css`。`theme-flat.css` 保留为相同入口的兼容别名，新的页面只需使用 `ux.css`。主题通过根元素 `data-bs-theme="light|dark"` 切换，不写浏览器存储。

```text
python -I -B tools/uiux_check.py tokens
python -I -B tools/uiux_check.py contrast --strict
python -I -B tools/uiux_check.py scan css/ux.css --strict
python -I -B -m unittest discover -s tests -p "test_*.py"
node tests/composer.test.cjs
```

前三条输出 JSON，成功退出 0，失败退出 1；参数错误遵循 argparse 的退出码 2。路径可从模块目录传入，也可从其他位置传入显式路径。扫描只读取明确列出的 CSS 文件，不递归扫描、不记录源代码正文；默认不写文件。

兼容参数：`tokens --tokens FILE --css FILE`、`contrast --tokens FILE`，以及 `scan --json --max 40 --baseline FILE --save-baseline NEW_FILE`。`--max` 仅限制显示条数，不改变总数或失败判定。显式保存基线使用独占新建，已有文件或链接一律拒绝覆盖。基线只能豁免已登记的警告；外链、旧式脚本表达式等错误始终失败。基线可能含本机路径，仅应本地保存，不默认纳入分享包。

新令牌格式为 `synapse-ui/1`，新基线格式为 `synapse-ui-baseline/1`。旧版的令牌、历史扫描基线和字号/半径整数列表不自动移植；传入不兼容 JSON 会明确失败，须先按新格式重新审核。Bootstrap 的上游样式由 vendor 文件提供，不用旧规则重写或扫描整份上游样式。自定义字号建议 0.75–6 rem/em、半径 0–2 rem/em（圆形可用 0–50%）、动效 0–500 ms；变量、calc/clamp 保持由实际渲染验收，静态工具不猜测计算结果。绝对 px 尺度给出警告；这些是新模块的通用提示，非原有离散配方或审批限制。

## 验证范围

令牌检查核对 JSON 与 CSS；对比度检查覆盖声明的十组主题/颜色配对；扫描检查外链、旧式脚本表达式、焦点移除和绕开令牌的颜色。它们不计算浏览器最终样式，不替代 Bootstrap 全部组件、视觉布局、键盘和读屏验收。演示中的进度与状态均为虚构数据。

公共接口及接入边界见 [交互契约](docs/CONTRACT.md)，人工验收见 [验收清单](docs/ACCEPTANCE.md)。本模块自编代码与第三方 Bootstrap 的许可范围应由发行者分别声明；本说明不替发行者决定许可证。
