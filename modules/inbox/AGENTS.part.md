## 协作
- 做完、卡住或需要用户决定时，任务书没写回报方式就运行 `{{PYTHON}} ops/inbox.py send --task <任务名> --status DONE|BLOCKED|NEED_DECISION|FAILED --summary "<一两句>" --file <结果文件>`。要用户定的加 `--recommend <推荐项>`；同一件事再报用同一个任务名（或 `--key`），只保留最新一条。
