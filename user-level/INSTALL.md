# 显式中性宿主守卫

本地守卫仅检查宿主明确提供的事件。不会安装全局设置、自动载入材料、启动模型或读取禁区正文。默认 privacy_guard.json 的禁区为空，负责人须在已授权范围配置并用合成路径验证。

输入 schema 为 synapse-host-event/1，event 为 tool.before，字段还包括 project_root、source 和 tool{name,input}。返回 synapse-host-decision/1，decision 为 allow、deny 或 rewrite；改写的请求在 tool_input 中。来源字符串不是认证，受信宿主必须独立核对来源与权限，并在执行前强制应用决策。

```text
python -I -B guard.py --config CONFIG
```

事件从标准输入传入。缺配置、坏配置、错误或不支持的事件一律返回固定拒绝；--version 仅报告版本。宿主可通过 SYNAPSE_PROJECT_ROOT 明确提供受信项目根，不接受其他专属环境变量。

通用规则仍包括 deny_paths、deny_globs、ancestor_search、readonly_paths 与 protect_paths。exclude 需要宿主实际支持并验证请求改写，否则选择拒绝。消息中提到路径不等于访问，真实目标参数仍检查。不得通过脚本、链接或其他执行端转取禁区内容。

守卫不是系统隔离；变量、脚本内部访问、别名、链接、映射路径及不支持工具可能不能可靠识别。每个执行端独立核权，不使用真实受限文件测试。许可限制见 LICENSE 第10条。

source 值必须为 trusted-host，但该字符串不构成认证。可选 payload 必须是对象；payload.cwd 只决定相对工具路径的解析位置，不改变 project_root 表示的项目身份。若设置 SYNAPSE_PROJECT_ROOT，必须与事件项目身份一致，否则拒绝。
