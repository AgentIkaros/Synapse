import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import auto_scan  # noqa: E402


class FakeTime:
    def __init__(self, step=0.0):
        self.t = 1000.0
        self.step = step
        self.sleeps = []

    def clock(self):
        self.t += self.step
        return self.t

    def sleep(self, s):
        self.sleeps.append(s)
        self.t += s


class AutoScanTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        self.cfg = {'scan': {'enabled': True, 'cpu_max_pct': 70, 'min_interval_min': 30, 'storage_min_interval_min': 360,
                             'time_budget_s': 180}}
        self.save_cfg()
        (self.root / 'app').mkdir()
        (self.root / 'app' / 'shop.py').write_text('def order(): pass\n', encoding='utf-8')
        self.gen = self.root / 'knowledge' / 'generated'
        self.cpu = mock.patch.object(auto_scan, 'cpu_percent', lambda *a, **k: 5.0)
        self.cpu.start()

    def tearDown(self):
        self.cpu.stop()
        self.tmp.cleanup()

    def save_cfg(self):
        (self.root / 'project.json').write_text(json.dumps(self.cfg), encoding='utf-8')

    def run_once(self, **kw):
        ft = kw.pop('ft', None) or FakeTime()
        return auto_scan.run(self.root, sleep=ft.sleep, clock=ft.clock, **kw), ft

    def log(self):
        return [json.loads(x) for x in (self.gen / 'autoscan.log').read_text(encoding='utf-8').splitlines()]

    def test_full_run_and_interval(self):
        rec, _ = self.run_once(no_build=True)
        self.assertEqual(rec['status'], 'ok')
        self.assertEqual(rec['code_files'], 1)
        self.assertEqual(rec['storage_complete'], 1)
        self.assertTrue((self.gen / 'code-index.json').is_file())
        self.assertTrue((self.gen / 'storage.json').is_file())
        self.assertFalse((self.gen / '.autoscan.lock').exists())
        rec2, _ = self.run_once(no_build=True)
        self.assertEqual(rec2.get('code'), 'interval')
        self.assertEqual(rec2.get('storage'), 'interval')
        rec3, _ = self.run_once(no_build=True, force=True)
        self.assertIn('code_files', rec3)
        self.assertIn('storage_complete', rec3)
        # 代码间隔到期、空间间隔未到
        state = json.loads((self.gen / 'autoscan-state.json').read_text(encoding='utf-8'))
        state['code_last'] -= 31 * 60
        (self.gen / 'autoscan-state.json').write_text(json.dumps(state), encoding='utf-8')
        rec4, _ = self.run_once(no_build=True)
        self.assertIn('code_files', rec4)
        self.assertEqual(rec4.get('storage'), 'interval')
        log = self.log()
        self.assertEqual(len(log), 4)
        for r in log:
            self.assertTrue(all(isinstance(v, (int, float)) or k in ('status', 'code', 'storage') for k, v in r.items()))

    def test_disabled(self):
        self.cfg['scan']['enabled'] = False
        self.save_cfg()
        rec, _ = self.run_once()
        self.assertEqual(rec['status'], 'disabled')
        self.assertFalse((self.gen / 'code-index.json').exists())

    def test_lock_held_and_stale(self):
        self.gen.mkdir(parents=True)
        lock = self.gen / '.autoscan.lock'
        lock.write_text(f'pid={os.getpid()} at=now', encoding='utf-8')
        rec, _ = self.run_once(no_build=True)
        self.assertEqual(rec['status'], 'locked')
        self.assertTrue(lock.exists())
        old = time.time() - 31 * 60
        os.utime(lock, (old, old))
        rec, _ = self.run_once(no_build=True)
        self.assertEqual(rec['status'], 'ok')
        lock.write_text('pid=99999999 at=now', encoding='utf-8')     # 持有进程已不在
        rec, _ = self.run_once(no_build=True, force=True)
        self.assertEqual(rec['status'], 'ok')
        self.assertFalse(lock.exists())

    def test_cpu_high_skips(self):
        with mock.patch.object(auto_scan, 'cpu_percent', lambda *a, **k: 95.0):
            rec, ft = self.run_once(no_build=True)
        self.assertEqual(rec['status'], 'skipped_cpu')
        self.assertEqual(ft.sleeps, [30] * 5)
        self.assertFalse((self.gen / 'code-index.json').exists())
        self.assertEqual(self.log()[-1]['status'], 'skipped_cpu')

    def test_cpu_recovers_after_retry(self):
        seq = iter([90.0, 90.0] + [5.0] * 1000)
        with mock.patch.object(auto_scan, 'cpu_percent', lambda *a, **k: next(seq)):
            rec, ft = self.run_once(no_build=True)
        self.assertEqual(rec['status'], 'ok')
        self.assertEqual(ft.sleeps, [30, 30])

    def test_throttle_sleeps_and_budget(self):
        for i in range(450):
            (self.root / 'app' / f'm{i}.py').write_text('x = 1\n', encoding='utf-8')
        seq = iter([5.0, 95.0, 95.0] + [5.0] * 10000)
        ft = FakeTime(step=3.0)
        with mock.patch.object(auto_scan, 'cpu_percent', lambda *a, **k: next(seq)):
            rec, ft = self.run_once(no_build=True, ft=ft)
        self.assertEqual(rec['status'], 'ok')
        self.assertGreaterEqual(rec.get('throttle_sleeps', 0), 2)
        self.assertIn(5, ft.sleeps)
        # 预算很小：扫描中途停
        self.cfg['scan']['time_budget_s'] = 4
        self.save_cfg()
        rec, _ = self.run_once(no_build=True, force=True, ft=FakeTime(step=1.0))
        self.assertEqual(rec.get('budget_hit'), 1)

    def test_build_runs_kb(self):
        tools = self.root / 'knowledge' / 'tools'
        tools.mkdir(parents=True)
        (tools / 'kb.py').write_text('import sys, pathlib\npathlib.Path("built.txt").write_text(" ".join(sys.argv[1:]))\n'
                                     'sys.exit(3)\n', encoding='utf-8')
        rec, _ = self.run_once()
        self.assertEqual(rec['build_rc'], 3)
        self.assertEqual((self.root / 'built.txt').read_text(), 'build --if-changed')
        rec, _ = self.run_once(no_build=True, force=True)
        self.assertNotIn('build_rc', rec)

    def test_log_trim(self):
        self.gen.mkdir(parents=True)
        (self.gen / 'autoscan.log').write_text('{"t":1,"status":"ok"}\n' * 250, encoding='utf-8')
        self.run_once(no_build=True)
        self.assertEqual(len(self.log()), 200)

    def test_cpu_sampler_real(self):
        v = auto_scan.__dict__['cpu_percent']
        self.assertTrue(callable(v))
        self.cpu.stop()
        try:
            pct = auto_scan.cpu_percent(0.2)
        finally:
            self.cpu.start()
        self.assertTrue(0.0 <= pct <= 100.0)


if __name__ == '__main__':
    unittest.main()
