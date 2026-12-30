# 项目依赖图与状态投影 0.3.0

在发行根（含 tools/ 和 engineering-kit/ 的目录）运行下列命令。输出目录须位于发行根的同级，已获准写入且事先不存在。示例为合成快照，浏览器本地打开 index.html 即可。不会连接私有看板。

```text
python -I -B -X utf8 engineering-kit/0.4.5/kit/kit.py work engineering-kit/0.4.5/kit/examples/refactor ../Refactor
python -I -B -X utf8 engineering-kit/0.4.5/kit/kit.py work engineering-kit/0.4.5/kit/examples/catalog ../Catalog
```

**看图。** 工作台重构已验 2/6，第一轮 2/3。#03 正等独审，#04 依赖 #02 和 #03，所以不能开工。公共目录改版已验 4/6，#05 退修，#06 等待。父子层级只表达汇报关系。每张图都列出前置编号，移动图及较长的跨轮线只列编号，避免误连。图上时间来自样例时钟。

| 入口 | 约定 |
| --- | --- |
| brief.json | task-event/1。kind 为 architecture 时进入出图，read-only 不新建任何文件。scholar 和 research-relations 调用独立的[关系星图](../atlas/README.md)，不走项目状态图。 |
| plan.json | [work-map/1](GRAPH.md) 声明岗位、里程碑、轮次及有方向的 depends 和 gate。出图入口最多 60 个里程碑、160 条依赖，更多时拆子图。 |
| reviews.json | 独审事实快照。同版、非作者、证据未过期且晚于全部前置才计已验。审核失败或撤回会阻塞下游。 |
| host.json | 独立宿主快照的合成替身。将三个输入按 UTF-8、键排序、无多余空白的 JSON 摘要绑定。示例时钟、身份、有效期和 allow_local_render 只演示本地入口。 |
| projection.json | nodes 的上下游和 gate_in、gate_out 表示直接依赖。focus 供交互端定位，lines 表示直属关系。仅输出已验比例的分子和分母，不推断执行耗时。 |
| decisions.md | 同类补充核对合并一组，逐项保留理由、对象、版本、证据与可逆性。仅在本地显示项目总控拟交常驻助手的草案。机主保留决策权。此工具不发送消息。 |
| receipt.json | 是否渲染、样式版本、参考图匹配及本地状态。approved、sent、dispatch、published 均为 false。 |

[决定归集](AUTHORITY.md) 用合成的限时逐项请求来演示冲突处理。同一主题换编号重复提交时，两条均挂起，其余项保留。示例的限时字段只属于这种快照。一般发布许可看 [V9](../architecture/PROTOCOL.md)，未约定逐版批准或期限时不自行增加。

## 保持同一种视觉

- [设计目录](profiles.json) 区分架构工作图和通用关系图。V9 沿用已选 V8 逻辑图样式，项目状态图仍单独版本化。`scholar.reference` 指向相对于 `kit/` 的[关系图页面模板](../atlas/view.html)（`atlas/view.html`）。该项用于定位模板，不代表另附参考图或批准使用。入口还会核对 `tool`、`selection` 和宿主授权。paper-1 是另一个待选的项目状态实验稿，不替代个人看板或通用关系图。
- layout.json 定义字体、尺寸、间距与双主题。policy.py 核对本版来源和 baseline.json。样式参数不能从工作单传入。两套内置快照各有四份 SVG 结果可校验。换字体、间距、颜色或渲染结构后拒绝沿用原版。
- 新数据没有同内容的参考图时，reference_match 为 false，只输出明确标记的实验稿。浏览器字体回落也不能作为验收。可用 [图像回归](../qa/VISUAL.md) 在已安装对应浏览器和字体的本机比较八张对照图（旧版记录或专属基准未附）。字体不随包分发。
- 选定新视觉后，由受信任的维护者另编版本，留存选定样图、字体版本、样式参数、布局、工具和批准依据。生成者不能在工作单里改这些内容。基准用于检查漂移，篡改代码及基准本身需要由包外可信来源识别。
- 本包的通用工作图入口见 [套件说明](../README.md)。不附历史联测工作区，不监听外部会话。

停止使用新目录即可回退。不把示例快照转成真实授权，不把合成证据当作当前项目进展。
