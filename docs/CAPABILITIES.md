# 模块与使用条件

使用前请核对[许可第 10 条](../LICENSE)和[使用边界](GUIDE.md#许可与使用边界)。

下表“默认 basic”指手动新建时的默认模块组。[一句话配置](GUIDE.md#一句话配置)会先推荐方案。请核对实际选中的模块和依赖，确认后才安装并建立知识库。需要代码索引时，核对方案中的 `codeindex` 模块及获准的代码来源。模块安装本身不会启动服务或定时任务。[一句话配置的本地监测](GUIDE.md#本地更新)是另外一项可关闭的后台功能。

|模块|用途|默认 basic|声明依赖|入口|
|---|---|---|---|---|
|autoloop|自主科研迭代|否|kb|[代码](../modules/autoloop/root/ops/autoloop/auto_driver.py)|
|coscientist|构思锦标赛|否|autoloop|[代码](../modules/coscientist/root/ops/autoloop/cosci.py)|
|checks|统一质检|否|无声明|[代码](../modules/checks/root/ops/checks.py)|
|dispatch|派工护栏|否|kb, inbox|[代码](../modules/dispatch/root/ops/dispatch_check.py)|
|count|统一度量|否|无声明|[代码](../modules/count/root/ops/count.py)|
|kb|知识库与交接|是|无声明|[代码](../modules/kb/root/knowledge/tools/kb.py)|
|kbviz|知识库图谱|否|kb|[代码](../modules/kbviz/root/knowledge/tools/render.py)|
|codeindex|代码索引|否|无声明|[代码](../modules/codeindex/root/knowledge/tools/code_scan.py)|
|inbox|收件箱与待决|是|无声明|[代码](../modules/inbox/root/ops/inbox.py)|
|tasks|到期待办|是|无声明|[代码](../modules/tasks/root/ops/tasks.py)|
|autocommit|本地版本保护|是|无声明|[代码](../modules/autocommit/root/ops/autocommit.py)|
|release|单一数源|否|无声明|[代码](../modules/release/tools/release.py)|
|paper|论文九阶段|否|kb, autoloop, release, overleaf|[代码](../modules/paper/root/ops/paper/paper_gate.py)|
|overleaf|协作文稿|否|无声明|[代码](../modules/overleaf/tools/shared_doc.py)|
|uiux|Bootstrap 5.3.3 离线组件、主题与可访问性检查|否|无声明|[代码](../modules/uiux/tools/uiux_check.py)|
|collab|多人共享区|否|kb|[代码](../modules/collab/root/knowledge/tools/cloudsafe.py)|
|data|数据治理|否|无声明|[代码](../modules/data/tools/data.py)|

## 六个模块组

- basic　kb, inbox, tasks, autocommit
- code　basic, codeindex, checks
- coordinator　basic, dispatch, count
- research　coordinator, autoloop, coscientist, release, overleaf, paper
- team　basic, collab, data
- writing　basic, overleaf, release

## 外部条件

可选 autoloop 真运行需要受控的 Google Antigravity 环境、会话审计和独立来源审查适配器；coscientist 需要外部构思与非作者判断。联网检索须另行取得授权并提供所选 CLI，例如 Firecrawl。图谱在浏览器本地查看，导出需要 Node 与 Playwright。Git、TeX、字体、第三方库、协同服务、宿主钩子与目录写权限须按任务配置。见[来源及归属](THIRD-PARTY.md#来源及归属)。

## 评测边界

原记忆评测和独立基准数据改为使用者显式提供的获准外置输入，不随公开包分发。常用建项、工单、看板与图谱不以它们为输入。`memory-demo` 为合成冒烟；`test` 按 `public_checks_only` 范围报告检查，并将原数据评测列为 `not_run`；`score` 仍为无关的虚构轨迹重放。合成只验证流程，不提供原集成绩、独立盲测或真实能力结论。详见 [验证口径](../engineering-kit/0.4.5/kit/TESTS.md#外置评测与合成冒烟)。
