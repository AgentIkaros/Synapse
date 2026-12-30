"""后台自动扫描：代码索引 → 空间盘点（到期才跑）→ kb.py build --if-changed。供压缩前的 hook 调用。

  auto_scan.py --spawn      以脱离方式重新拉起自己后立刻返回 0（hook 只调这个）
  auto_scan.py [--force] [--no-build] [--root <目录>]   正式运行（前台）

开关和阈值都在 project.json 的 scan 段：enabled、cpu_max_pct、min_interval_min、storage_min_interval_min、time_budget_s。
状态：knowledge/generated/autoscan-state.json；日志：knowledge/generated/autoscan.log（每行一条 JSON，只留最近 200 行）。
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import code_scan  # noqa: E402
import filelock  # noqa: E402
try:
    import storage_scan  # noqa: E402   空间盘点在 data 模块里，没装就跳过
except ImportError:
    storage_scan = None
from scanlib import atomic_write_json, find_root, norm_path, read_json, scan_config  # noqa: E402

GEN = 'knowledge/generated'
LOCK_STALE_S = 30 * 60
LOG_KEEP = 200
CPU_RETRIES = 5
CPU_RETRY_WAIT_S = 30
CPU_THROTTLE_SLEEP_S = 5
BUILD_TIMEOUT_S = 300
DETACHED_PROCESS = 0x00000008
CREATE_NEW_PROCESS_GROUP = 0x00000200
CREATE_NO_WINDOW = 0x08000000


# ---------------------------------------------------------------- CPU

def _win_times():
    import ctypes
    from ctypes import wintypes

    class FT(ctypes.Structure):
        _fields_ = [('lo', wintypes.DWORD), ('hi', wintypes.DWORD)]
    idle, kern, user = FT(), FT(), FT()
    if not ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kern), ctypes.byref(user)):
        raise OSError('GetSystemTimes 失败')
    v = [(f.hi << 32) | f.lo for f in (idle, kern, user)]
    return v[0], v[1] + v[2]        # kernel 时间里已包含 idle


def _proc_times():
    with open('/proc/stat', encoding='ascii') as f:
        nums = [int(x) for x in f.readline().split()[1:]]
    idle = nums[3] + (nums[4] if len(nums) > 4 else 0)
    return idle, sum(nums)


def cpu_percent(interval=1.0):
    """全机 CPU 百分比：隔 interval 秒采两次。都取不到就当 0。测试里替换模块属性 cpu_percent 即可。"""
    reader = _win_times if sys.platform == 'win32' else _proc_times
    try:
        i1, t1 = reader()
        time.sleep(interval)
        i2, t2 = reader()
    except Exception:  # noqa: BLE001
        return 0.0
    dt = t2 - t1
    return 0.0 if dt <= 0 else max(0.0, min(100.0, 100.0 * (1 - (i2 - i1) / dt)))


def lower_priority():
    try:
        if sys.platform == 'win32':
            import ctypes
            k32 = ctypes.windll.kernel32
            k32.SetPriorityClass(k32.GetCurrentProcess(), 0x40)   # IDLE_PRIORITY_CLASS
        else:
            os.nice(19)
    except Exception:  # noqa: BLE001
        pass


# ---------------------------------------------------------------- 辅助

def gen_dir(root):
    return Path(root) / GEN


def append_log(root, record):
    path = gen_dir(root) / 'autoscan.log'
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        lines = path.read_text(encoding='utf-8-sig').splitlines()
    except OSError:
        lines = []
    lines.append(json.dumps(record, ensure_ascii=False, separators=(',', ':')))
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text('\n'.join(lines[-LOG_KEEP:]) + '\n', encoding='utf-8', newline='\n')
    os.replace(tmp, path)


def pick_python(proj):
    py = proj.get('python')
    if isinstance(py, str) and py and '{{' not in py:
        p = norm_path(py)
        if p.is_file():
            return str(p)
    return sys.executable


def run_build(root, proj):
    kb = Path(root) / 'knowledge' / 'tools' / 'kb.py'
    if not kb.is_file():
        return None
    try:
        r = subprocess.run([pick_python(proj), str(kb), 'build', '--if-changed'], cwd=str(root),
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           timeout=BUILD_TIMEOUT_S, creationflags=CREATE_NO_WINDOW if sys.platform == 'win32' else 0)
        return r.returncode
    except subprocess.TimeoutExpired:
        return -2
    except OSError:
        return -1


# ---------------------------------------------------------------- 主流程

def run(root, force=False, no_build=False, sleep=time.sleep, clock=time.monotonic, wall=time.time):
    """正式运行一次，返回写进日志的那条记录。CPU 采样走模块属性 cpu_percent（测试可替换）。"""
    root = Path(root).resolve()
    t0 = clock()
    rec = {'t': int(wall()), 'status': 'ok'}
    proj, cfg, _ = scan_config(root)
    if not cfg.get('enabled', True):
        rec['status'] = 'disabled'
        append_log(root, rec)
        return rec
    gen_dir(root).mkdir(parents=True, exist_ok=True)
    try:
        with filelock.hold(gen_dir(root) / '.autoscan.lock', wait_s=0, stale_s=LOCK_STALE_S, label='auto_scan'):
            _run_locked(root, proj, cfg, rec, force, no_build, sleep, clock, wall, t0)
    except ValueError:
        rec['status'] = 'locked'
    except Exception as e:  # noqa: BLE001
        rec['status'] = 'error'
        rec['error'] = type(e).__name__
    rec['seconds'] = round(clock() - t0, 2)
    append_log(root, rec)
    return rec


def _run_locked(root, proj, cfg, rec, force, no_build, sleep, clock, wall, t0):
    cpu_max = float(cfg.get('cpu_max_pct', 70))
    budget = float(cfg.get('time_budget_s', 180))
    mod = sys.modules[__name__]

    for i in range(CPU_RETRIES + 1):
        pct = mod.cpu_percent()
        rec['cpu'] = round(pct, 1)
        if pct <= cpu_max:
            break
        if i == CPU_RETRIES:
            rec['status'] = 'skipped_cpu'
            return
        sleep(CPU_RETRY_WAIT_S)
    rec['cpu_wait_s'] = round(clock() - t0, 1)

    last = {'t': clock()}

    def throttle():
        """返回 True 表示该停（超时间预算）；CPU 高就每次睡 5 秒，直到降下来。采样每 5 秒最多一次（采样本身要 1 秒）。"""
        while True:
            if clock() - t0 > budget:
                rec['budget_hit'] = 1
                return True
            if clock() - last['t'] < CPU_THROTTLE_SLEEP_S:
                return False
            last['t'] = clock()
            if mod.cpu_percent() <= cpu_max:
                return False
            rec['throttle_sleeps'] = rec.get('throttle_sleeps', 0) + 1
            sleep(CPU_THROTTLE_SLEEP_S)

    state_p = gen_dir(root) / 'autoscan-state.json'
    state = read_json(state_p, {}) or {}
    now = wall()

    if force or now - state.get('code_last', 0) >= float(cfg.get('min_interval_min', 30)) * 60:
        idx = code_scan.scan(root, throttle=throttle)
        st = idx['stats']
        rec.update(code_files=st['parsed'], code_rescanned=st['rescanned'], code_removed=st['removed'], code_s=st['seconds'])
        state['code_last'] = now
    else:
        rec['code'] = 'interval'

    storage_pending = (gen_dir(root) / 'storage-state.json').is_file()
    remaining = budget - (clock() - t0)
    due = force or storage_pending or now - state.get('storage_last', 0) >= float(cfg.get('storage_min_interval_min', 360)) * 60
    if storage_scan is None:
        rec['storage'] = 'not_installed'
    elif due and remaining > 1:
        r = storage_scan.scan(root, budget_s=remaining, throttle=throttle)
        rec.update(storage_complete=int(r['complete']), storage_files=r['total_files'], storage_s=r['seconds'])
        if r['complete']:
            state['storage_last'] = now
    else:
        rec['storage'] = 'interval' if not due else 'no_budget'
    atomic_write_json(state_p, state)

    if not no_build:
        rc = run_build(root, proj)
        if rc is not None:
            rec['build_rc'] = rc


def spawn(argv):
    """脱离当前进程重新拉起自己（去掉 --spawn），立刻返回。"""
    args = [sys.executable, str(Path(__file__).resolve())] + [a for a in argv if a != '--spawn']
    kw = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
    if sys.platform == 'win32':
        kw['creationflags'] = DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW
    else:
        kw['start_new_session'] = True
    subprocess.Popen(args, **kw)
    return 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    ap = argparse.ArgumentParser(description='后台自动扫描')
    ap.add_argument('--spawn', action='store_true')
    ap.add_argument('--force', action='store_true')
    ap.add_argument('--no-build', action='store_true')
    ap.add_argument('--root')
    a = ap.parse_args(argv)
    if a.spawn:
        return spawn(argv)
    code_scan.utf8_stdout()
    root = norm_path(a.root).resolve() if a.root else find_root()
    lower_priority()
    rec = run(root, force=a.force, no_build=a.no_build)
    print(json.dumps(rec, ensure_ascii=False))
    return 0 if rec['status'] in ('ok', 'disabled', 'locked', 'skipped_cpu') else 1


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception as e:  # noqa: BLE001
        print(f'auto_scan 出错：{type(e).__name__}: {e}', file=sys.stderr)
        sys.exit(2)
