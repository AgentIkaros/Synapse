import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import storage_scan  # noqa: E402


def write(root, rel, size):
    p = Path(root) / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b'x' * size)


class StorageScanTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        (self.root / 'project.json').write_text(json.dumps({
            'guard': {'deny_paths': ['secret'], 'deny_globs': ['*.key']},
            'scan': {'storage_roots': ['.']}}), encoding='utf-8')
        write(self.root, 'a/b/c/d/e/deep.bin', 5000)
        write(self.root, 'a/b/c/d/other.bin', 1000)
        write(self.root, 'a/top.bin', 300)
        write(self.root, 'media/img/big.png', 9000)
        write(self.root, 'secret/s.bin', 777777)
        write(self.root, 'a/token.key', 55555)
        self.out = self.root / 'knowledge/generated/storage.json'

    def tearDown(self):
        self.tmp.cleanup()

    def result(self):
        return json.loads(self.out.read_text(encoding='utf-8'))

    def test_full_scan_aggregates_and_guard(self):
        r = storage_scan.scan(self.root)
        self.assertTrue(r['complete'])
        data = self.result()
        self.assertEqual(data['schema_version'], 1)
        self.assertTrue(data['complete'])
        dirs = {d['path']: d for d in data['dirs']}
        self.assertEqual(dirs['a/b/c']['bytes'], 6000)          # 更深的并入第 3 层
        self.assertEqual(dirs['a/b/c']['files'], 2)
        self.assertTrue(all(d.count('/') <= 2 for d in dirs))
        self.assertNotIn('secret', json.dumps(data))
        self.assertNotIn('token.key', json.dumps(data))
        self.assertEqual(data['largest_files'][0], {'path': 'media/img/big.png', 'bytes': 9000})
        self.assertEqual(data['growth'], [])
        self.assertEqual(data['total_bytes'], sum(d['bytes'] for d in data['dirs']))

    def test_budget_resume(self):
        runs = 0
        while True:
            runs += 1
            r = storage_scan.scan(self.root, budget_s=0)   # 每次只扫一个目录
            if r['complete']:
                break
            self.assertTrue((self.root / 'knowledge/generated/storage-state.json').is_file())
            self.assertFalse(self.result()['complete'])
            self.assertLess(runs, 50)
        self.assertGreater(runs, 3)
        self.assertFalse((self.root / 'knowledge/generated/storage-state.json').exists())
        def real(data):   # 去掉盘点自己的产物目录再比
            return {d['path']: d['bytes'] for d in data['dirs'] if not d['path'].startswith('knowledge')}
        resumed = real(self.result())
        storage_scan.scan(self.root)
        self.assertEqual(real(self.result()), resumed)

    def test_partial_does_not_replace_complete_and_growth(self):
        storage_scan.scan(self.root)
        first = self.result()
        write(self.root, 'media/img/new.png', 20000)
        r = storage_scan.scan(self.root, budget_s=0)
        self.assertFalse(r['complete'])
        self.assertEqual(self.result()['generated_at'], first['generated_at'])
        self.assertTrue(self.result()['complete'])
        while not storage_scan.scan(self.root, budget_s=0)['complete']:
            pass
        data = self.result()
        self.assertEqual(data['growth'][0], {'path': 'media/img', 'bytes': 29000, 'delta': 20000})
        self.assertTrue((self.root / 'knowledge/generated/storage-prev.json').is_file())

    def test_throttle_stop(self):
        for i in range(250):
            write(self.root, f'many/f{i}.bin', 1)
        write(self.root, 'zz/later.bin', 1)
        r = storage_scan.scan(self.root, throttle=lambda: True)
        self.assertFalse(r['complete'])

    def test_summary(self):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = storage_scan.main(['--root', str(self.root), '--summary'])
        self.assertEqual(rc, 1)
        for i in range(30):
            write(self.root, f'd{i:02d}/f.bin', 100 + i)
        storage_scan.scan(self.root)
        text = storage_scan.summary(self.root)
        self.assertLessEqual(len(text.splitlines()), 20)
        self.assertIn('完整', text)
        self.assertIn('media/img', text)
        storage_scan.scan(self.root, budget_s=0)
        self.assertIn('新一轮在进行', storage_scan.summary(self.root))


if __name__ == '__main__':
    unittest.main()
