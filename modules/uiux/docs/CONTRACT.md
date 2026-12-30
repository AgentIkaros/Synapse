# 交互契约

`window.SynapseInput.guardTextOnly(value)` 仅接受字符串并返回去掉首尾空白的字符串；其他类型抛出 TypeError。它不解释 Markdown 或 HTML，也不替代服务端验证。

`window.SynapseInput.createInput(container, {onSubmit})` 在显式 DOM 容器中追加一张带标签的表单，返回 `{input, form, destroy()}`。`input.value` 可读写；回调可选，接收清理后的文本，可返回 Promise。表单自身阻止导航/提交，接受 1–2000 字符，在忙碌时拒绝重复提交。成功后只用 `textContent` 写预览；失败保留旧预览并显示通用错误，不显示异常正文。回调自己产生的副作用由接入方负责。

同一容器再次调用时返回原句柄，避免重复表单。`destroy()` 幂等地移除本组件与事件监听；不删除容器内的其他内容。销毁后的异步回调完成也不会重新写页面。销毁后可以重新挂载。

只在 `[data-synapse-demo]` 容器自动挂载；其他容器必须显式调用。脚本以 defer 加载，或在 DOM 就绪后加载。`[data-theme-toggle]` 按钮切换根元素的 Bootstrap 主题并更新 aria-pressed，不持久保存设置。除这两个显式标记外，不自动查找业务表单。

加载顺序：本地 Bootstrap CSS → `css/ux.css` → `js/composer.js`。兼容入口 `theme-flat.css` 可替代 ux.css，勿重复加载。模块不提供 Bootstrap 的弹窗、下拉菜单或轮播脚本；示例展开区使用原生 details。
