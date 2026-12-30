"""知识库共用文件锁：拿不到就等；锁的主人进程已不在、或锁超过时限，判为陈旧锁，清掉再拿并记日志。

锁文件内容：pid=<进程号> at=<UTC 时间>。时限按锁文件修改时间算。
Windows 上判进程存活用 OpenProcess + GetExitCodeProcess（不能用 os.kill(pid, 0)：Windows 上 0 是 CTRL_C_EVENT）。
"""
from contextlib import contextmanager
from datetime import datetime, timezone
import os
from pathlib import Path
import re
import sys
import time


def pid_alive(pid):
    if pid <= 0:
        return False
    if sys.platform == 'win32':
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL('kernel32', use_last_error=True)
        k32.OpenProcess.restype = wintypes.HANDLE
        handle = k32.OpenProcess(0x1000, False, pid)        # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return ctypes.get_last_error() == 5             # 拒绝访问 = 进程在，只是没权限
        try:
            code = wintypes.DWORD()
            if not k32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return True
            return code.value == 259                        # STILL_ACTIVE
        finally:
            k32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _now():
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def stale_reason(path, stale_s):
    """锁是否陈旧；陈旧返回原因，否则 None。读不到内容时只按时限判。"""
    try:
        age = time.time() - path.stat().st_mtime
        text = path.read_text(encoding='utf-8', errors='replace')
    except FileNotFoundError:
        return None
    except OSError:
        return None
    m = re.search(r'pid=(\d+)', text)
    if m and not pid_alive(int(m.group(1))):
        return f'锁的进程 {m.group(1)} 已不在'
    if age > stale_s:
        return f'锁已 {age:.0f} 秒（超过 {stale_s} 秒）'
    return None


@contextmanager
def hold(path, *, wait_s, stale_s, label, log_path=None):
    """拿锁：等最多 wait_s 秒；遇到陈旧锁清掉再拿（记日志）。拿不到抛 ValueError（前缀 label）。"""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    log_path = Path(log_path) if log_path else path.with_name(path.name + '.log')
    deadline = time.monotonic() + wait_s
    while True:
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            break
        except FileExistsError:
            why = stale_reason(path, stale_s)
            if why:
                try:
                    holder = path.read_text(encoding='utf-8', errors='replace').strip()
                    path.unlink()
                    with open(log_path, 'a', encoding='utf-8', newline='\n') as f:
                        f.write(f'{_now()} pid={os.getpid()} 清掉陈旧锁 {path.name}（{why}；原内容 {holder}）\n')
                except FileNotFoundError:
                    pass
                except OSError:
                    time.sleep(0.3)
                continue
            if time.monotonic() > deadline:
                holder = ''
                try:
                    holder = path.read_text(encoding='utf-8', errors='replace').strip()
                except OSError:
                    pass
                raise ValueError(f'{label}: {path} 被占用（{holder}），等了 {wait_s} 秒还没放；对方还在跑，稍后重试')
            time.sleep(0.5)
    try:
        os.write(fd, f'pid={os.getpid()} at={_now()}'.encode())
        os.close(fd)
        yield
    finally:
        try:
            path.unlink()
        except FileNotFoundError:
            pass
