# 工程图的来源与用途

母版与架构图设计 · AgentIkaros。署名沿用 [母版声明](CREDITS.md) 和 [署名数据](credit.json)，仅适用于声明的范围。复现结果说明工程图的生成路径，无法代替权属确认或再分发许可。

| 图 | 内容与用途 | 数据及生成链 |
|---|---|---|
| [协作逻辑图](01-collaboration.png) | 26 个工程节点，展示并行、独审、交付及回查 | [流程](workflow.json) → [绘图脚本](draw.py) → [矢量图](01-collaboration.svg) 和 [页面](01-collaboration.html) → [导出](render.cjs) |
| [科研逻辑图](02-research.png) | 24 个科研节点，展示方案、试验、反证和换路 | 同一流程与绘图脚本 → [矢量图](02-research.svg) 和 [页面](02-research.html) → 同一导出脚本 |
| [对话与分工](03-conversation-topology.png) | 15 个图节点，展示项目边界和岗位传递，可切换路径 | [架构契约](contract.json) → [拓扑脚本](draw_topology.py) → [关系数据](03-conversation-topology.json)、[矢量图](03-conversation-topology.svg) 与 [交互页面](03-conversation-topology.html) → [导出与交互检查](topology.cjs) |
| [协作工单图](../assign/01-work.png) | 在工程节点上叠加本轮工单的用途标签 | 协作矢量图与 [工单绑定](../assign/bindings.json) → [标签脚本](../assign/visual.py) → [页面](../assign/01-work.html) → [导出与几何检查](../assign/render.cjs) |
| [科研工单图](../assign/02-study.png) | 在科研节点上叠加用途标签，供查阅可用动作 | 科研矢量图与同一绑定及标签脚本 → [页面](../assign/02-study.html) → 同一几何检查与导出脚本 |

五张 PNG 的尺寸均为 5400 × 3625。五个页面均直接内联 SVG，不嵌入照片、外部图像或字体文件。字形由浏览器按系统可用字体选择。看板、项目生成器和工单指引按这些相对路径引用图片。

## 离线复核方法

在单独、获准的临时工程中操作，保留脚本及输入的相对目录。先保留一套原图供比对，生成目标使用空目录。仅运行经过核查的本地脚本。绘图使用 Python，栅格化另需本地 Node、Playwright Core 和 Edge 或兼容 Chromium。按所用环境设置 PLAYWRIGHT_CORE 与 EDGE_BIN，不随图提供浏览器或字体。

1. 运行 draw.py 和 draw_topology.py，再运行相邻 assign 目录的 visual.py。后者要求两个页面与 steps.md 尚未存在。
2. 向 render.cjs 传入尚未创建的输出目录。拓扑页用 topology.cjs 的目录参数和 --create 生成。工单页由相邻 assign 目录的 render.cjs 在页面目录生成。同名 PNG 已存在时，部分脚本执行比对。
3. 对照五张 PNG、五个页面、三个 SVG、拓扑关系数据与 [节点工单索引](../assign/steps.md)。同一离线环境已逐字节复现这 15 件。浏览器、字体、系统和换行差异可能影响其他环境的结果。
