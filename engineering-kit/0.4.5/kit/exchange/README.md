# 跨项目事实交换（可选合成演示）

默认不接入任何项目。仅可信宿主在单进程、串行、独占的临时目录内运行。使用 Python 3.10 标准库，在本目录执行下列命令。末行 JSON 给出实测 UTC、通过项、跳过项和样例。失败会以非零退出。

```powershell
python -I -B -X utf8 demo.py
```

## 最小接入

将发行根下的 `engineering-kit/0.4.5/kit/` 作为标准 Python 导入目录时可用以下示例。目录由宿主预先创建并确认授权，不接收模型指定的位置。真实执行必须由宿主独立判定接收者身份、分享授权和时限，以下 True 仅模拟一次授权。

```python
from exchange import Exchange
from pathlib import Path
from tempfile import TemporaryDirectory
import time

with TemporaryDirectory() as root:
    x = Exchange()
    a, b = Path(root) / "a", Path(root) / "b"
    a.mkdir()
    b.mkdir()
    src, dst = x.register("Alpha", a), x.register("Beta", b)
    v = x.publish(src, unit="cm")
    h = x.share(src, dst, version=v, until=int(time.time()) + 60, authorized=True)
    d = x.derive(dst, h)
    assert x.read(dst, d)["fact"] == {"mm_per_unit": 10}
    x.revoke(h)
    assert x.read(dst, h) is None and x.read(dst, d) is None
```

- 每个项目只有一个版本序列。登记拒绝同名（忽略大小写）、重复 ID、同目录、嵌套目录和非空目录。仅登记接受绝对本地路径，后续只取宿主生成的标识。每版使用独占新建的固定文件名。检查路径组件的符号链接及 Windows 重解析标记，拒绝多硬链接的来源文件。
- 原始文件含本地合成备注和未结标记。共享只投影长度单位 m、cm 或 mm，派生只做一次单位换算。返回来源随机 ID、版本、事实及固定的 grants_permission=False。接收目录不落副本。无全文、目录、项目名、私有状态或指令传递，不能据此发布或改变权限。
- share 默认拒绝。until 为 UTC Unix 秒，达到截止即失效。read 每次检查目标、双方目录、最新版本、时限、源文件及其宿主内存摘要。失效返回 None。撤回原引用同时撤掉该授权的全部派生，另行授权独立存在。换版不继承授权。disconnect(src) 终止涉及该项目的全部授权。需要撤销整个项目时调用它。无轮询，未发生读取的短暂离线需宿主主动报告。
- 回退可停止调用并释放实例，登记与授权不会跨进程恢复。源文件随演示临时目录清理。已看过、截屏或另存的内容无法收回。宿主不能缓存事实供后续查询，必须逐次解析引用。没有跨机器同步、认证服务、系统权限隔离或防并发换链能力。依赖可信时钟、可信宿主和独占目录，不能将对象直接交给不可信调用方。未接真实记忆、生产环境或旧 memory 模块。

2026-12-18 17:52:17 UTC，Windows Python 3.10.11 合成自测通过 28 项。实际硬链接拒绝通过，宿主未能建立真实符号链接，跳过该项。重解析标记另用模拟测试通过。该结果仅覆盖程序行为，尚需独立验收。
