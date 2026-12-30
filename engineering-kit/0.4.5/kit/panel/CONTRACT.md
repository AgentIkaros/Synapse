# 项目看板 team-board/1

在发行根（含 tools/ 和 engineering-kit/ 的目录）运行 `python -I -B -X utf8 engineering-kit/0.4.5/kit/kit.py init astra ../Example --demo-board` 生成含 9 条合成任务的演示，打开 ../Example/BOARD.html。日常项目使用 `python -I -B -X utf8 engineering-kit/0.4.5/kit/kit.py init astra ../MyProject --project blue-notes --title 蓝图`。两个输出目录都须位于发行根的同级，且事先不存在。空项目从 board/initial.json 开始，读取方仅展示已导入数据。源端更新整份文件时提升 seq 并使用真实 now，保留各行各自的读回与证据时刻。项目标识、名称、演示标志必须一致。写入方在发布快照前须核实来源和脱敏，不靠标题推定身份。

双击 HTML 无网络请求，选择“导入快照”查看历史。已有同源只读适配时，在数字回环地址的本机页面点“连接本机”，前台约每 5 秒读取同目录 status.json，支持 ETag。闲置满 120 秒或离开页面会暂停。重新连接先读完整版本。网页没有派工、批准、发信、收集对话或改写宿主的接口。旧状态不会被轮询变成新进度。正常 TTL 范围是 0 ≤ 年龄 < 120000 毫秒。

单个项目根使用 BOARD.html。内嵌快照限定 project，名称和范围由项目所有者指定。demo.json 是合成演示。所有时间为 UTC 毫秒。人工导入完整 JSON 或由现有本地只读服务提供同目录 status.json，不连接远程地址。空项目 rows 可以为空。版本号 seq 每次内容改变递增，同一 seq 只许完全相同的内容。旧版及同序冲突不能覆盖新状态。

顶层字段固定为 schema、project、name、demo、seq、now、ttl、rows。每行固定 key、round、post、node、title、owner、host、runtime、attention、deps、parent、next、observedAt、ok、proof。host 可用 `Codex`、`AGY`（Google Antigravity 的快照值）、`DSH` 或 `Local`。看板显示 Google Antigravity 全名。runtime 取 active、idle、unknown。attention 取 none、input、approval、internal。input 与 approval 需要本人，internal 由线内自解。证据与状态各自独立。null 表示没有证据，否则 proof 包含 at、kind（delivered 或 checked）、text、artifact（null 或已登记的包内相对文件）。只交脱敏描述，禁止私信、原始对话、设备身份、凭据和本机路径。

parent 是上级 key，deps 为依赖 key 数组，只能指向本项目已有行。round 为从 0 开始的非负整数。行的优先级不改写轮次或依赖。主界面经 window.showPanel(snapshot,connection) 更新，connection.mode 取 demo、offline、live、disconnected。demo 表示合成范例，时间固定在样例，offline 只表示历史快照，disconnected 不保留正在运行的判断。live 也须 `ok=true`、`observedAt` 为正的安全整数且满足 `0 ≤ now - observedAt < 120000` 毫秒，才可能显示当前信号。时间差恰好 120000 毫秒时已过期。刷新不更新实质证据时间，未接入不默认运行。
