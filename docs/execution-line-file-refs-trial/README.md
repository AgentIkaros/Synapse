# 执行线文件关联（隔离原型）
执行线（line）、项目和任务分别用已有稳定 ID；一份文件可在同项目的多个已授权对象下引用，但不复制原件。主题组内每版有显式版本号、标签和一个由获授权者明确标记的定稿。如果定稿不见或内容疑似变化，仍显示那个版本标志及提醒，不自动让新文件顶替它。

## CLI
Node 24，无 npm 依赖。下例从本目录运行，参数为本地索引数据库、合成角色、命令和参数。仅测试数据库，不接生产身份：
```text
node cli.mjs demo.sqlite policy-admin bootstrap bootstrap.json
node cli.mjs demo.sqlite editor group group.json
node cli.mjs demo.sqlite editor organize manifest.json
node cli.mjs demo.sqlite editor organize manifest.json --apply
node cli.mjs demo.sqlite editor register entry.json
node cli.mjs demo.sqlite editor link link.json
node cli.mjs demo.sqlite editor current link.json
node cli.mjs demo.sqlite controller view object.json
node cli.mjs demo.sqlite controller reverse FILE_ID
node cli.mjs demo.sqlite editor relink relink.json
```
bootstrap.json 结构：`{"objects":[{"object":{"projectId":"learning","kind":"line","objectId":"index"},"grants":{"editor":true,"controller":false}}],"roots":[{"id":"learning-root","projectId":"learning","base":"<PROJECT_ROOT>/example","grants":{"editor":true,"controller":false}}]}`。值 true 表示可写，false 表示只读；未列角色无权。目录必须是已授权测试目录且与已有白名单不重叠。下面各文件只替换已经核定的稳定 ID。

- object.json：`{"projectId":"learning","kind":"line","objectId":"index"}`。
- group.json：`{"object":{"projectId":"learning","kind":"line","objectId":"index"},"group":{"topic":"逐段脱敏索引"}}`，回传 groupId。
- manifest.json：`[{"object":{"projectId":"learning","kind":"line","objectId":"index"},"file":{"groupId":"GROUP_ID","rootId":"learning-root","rel":"deliverable.txt","label":"索引草案","version":"v1"}}]`，register 接受中间那个对象。目录相对文件名只由写入方提交，不向读取方出现在视图中。
- link.json：`{"object":{"projectId":"learning","kind":"line","objectId":"index"},"fileId":"FILE_ID"}`；relink.json 同结构再加 `"newRelative":"renamed.txt"`。只有原身份和元数据能核对时重链才保留 fileId；不扫描猜文件。
- root 管理员可执行 `revoke ROOT_ID` 仅停索引访问，不碰原件。

organize 默认 readonly dry-run，最多 25 条显式清单。检查输出中的 would-index / unchanged / rejected。仅在已获准时加 --apply；逐条写索引，输出 indexed / unchanged / rejected + fileId（可用时）。退出码 3 代表存在拒绝项并仍有逐条回执，已成功项不回滚；修正被拒原因后重跑原清单，无变化项不重复建档。退出码 1 表示命令或设置问题，先核权限和索引路径，不猜生产目录。不移动、复制、上传、删除、扫描目录或读原件内容；本地测试中移动/删除只由测试夹具主动制造故障。状态“可用”只代表当前元数据匹配，不代表内容完整性、验收或行动授权。

## UI 字段和解释
对象 → `{groups:[{groupId,topic,versions:[{fileId,version,label,state,current}]}]}`；
文件 → `{fileId,links:[{projectId,kind,objectId}]}`，列表只含当前角色可读对象。仅按现有权限给对象链接，不能凭 fileId 本身扩大可见范围。前台可以算自己的可见条数，不能请求或显示全局条数、隐藏提示或有效路径。撤销目录/项目权限后不返回列表项，猜以前的 fileId 与不存在同回 not found。状态：available 是已登记位置/文件 ID/大小+修改时间相符，needs_relink 是路径不在、替换或无法安全确认（不区分无权的目录细节），changed 是同身份但元数据变化。current 显式定稿标志，不自行替换。保留脱敏 label，无绝对路径、文件名原型或 root path 字段。

局限：调用方角色为合成环境的可信输入；本原型没有真实 HTTP 鉴权、可点击的原件预览、共享文件下载、实时 watcher、ACL 管理员审计或深度文件完整性检查。Windows 稳定身份以系统暴露的 dev/ino 为前提；跨卷/复制若改变身份不得沿用原 ID。大小/修改时间不是密码学哈希。原件只作 stat 与路径/链接检查；若未来要打开或传输，需要另做安全句柄、并发路径替换防护和权限验证，不能直接复用此状态当批准。

复跑：`node e2e.mjs`、`node cli-e2e.mjs`。只创建合成临时文件。保留 JSON 验证回执，交付声称“完成”前核对正反向关联、当前版本标志与边界。部分失败按逐条回执恢复，不重新整理已经索引的项。

## 和执行线工作台配合
工作台先以自身的授权身份查项目/执行线，再取已有负责人、线状态和显式投递目标；文件索引只返工件和双向关联，不提供人员或收件地址，也不是路由服务。缺路由或歧义就停下来核验，不可由文件名、聊天、角色头衔或反查结果猜测。私密线不进通用视图；外部请求不是执行授权。
