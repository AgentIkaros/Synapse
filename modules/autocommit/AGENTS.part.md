## 协作
- 开工自检和派工检查不会提交。先用 `{{PYTHON}} ops/autocommit.py status --json` 查看状态；仅在独立项目仓、已核对全部改动、没有其他写入且获明确本地提交授权时，运行 `{{PYTHON}} ops/autocommit.py done --line <线名> --what "<做了什么>" --task <任务名>`。该命令包含全项目未忽略的新文件。
- 大改前如获授权，可用 `{{PYTHON}} ops/autocommit.py snapshot --what "<改动说明>"` 留底。失败即停，核对暂存和历史，不擅自清理。回退会改写工作区，另行确认目标和权限后才可使用 `{{PYTHON}} ops/autocommit.py undo`。
