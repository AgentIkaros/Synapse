# 组件与状态

| 组件 | 实现与用途 | 可访问性要求 |
|---|---|---|
| 导航、卡片、徽章、按钮、警告 | Bootstrap 本地 CSS 类 | 链接导航、按钮执行；禁用状态写明原因 |
| 输入适配器 | `SynapseInput.createInput` | 可见 label、aria-describedby、错误后聚焦输入 |
| 状态与预览 | role=status、output、textContent | 空、等待、成功、错误有文字；不解析 HTML |
| 主题切换 | data-bs-theme | 按钮 aria-pressed 与当前主题同步 |
| 进度 | Bootstrap progress | 可见数量与 aria-valuenow/max 一致；示例不代表实际工作 |
| 展开说明 | HTML details/summary | 浏览器原生键盘行为，无额外 JavaScript |

组件样式遵循 Bootstrap。自有 CSS 仅增加颜色令牌、容器宽度、焦点和预览换行；不复制 Bootstrap 的布局或组件源码。
