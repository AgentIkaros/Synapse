"""data 模块的测试：临时项目里建目录、扫描、状态码、deny 被守卫拦且不被遍历、隐私禁区排除、草稿、引用扫描、rule_stale、候选、hook。"""
from datetime import date, timedelta
import json
import re
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest

HERE = Path(__file__).resolve().parent
TPL = HERE.parents[1] / 'template'
LIB = HERE.parents[1] / 'modules'


def copy_tools(src, dst):
    """薄核心和各模块 root/ 里 src 这一层的工具（不含测试）拼到 dst：等于装了全部模块的项目。"""
    for base in [TPL] + sorted(LIB.glob('*/root')):
        d = base / src
        if d.is_dir():
            shutil.copytree(d, dst, ignore=shutil.ignore_patterns('test_*', '__pycache__'), dirs_exist_ok=True)



def _host_event(value, event="tool.before", project_root=None):
    """Synthetic fixed project identity, separately from a tool's current cwd."""
    if "schema" in value:
        return value
    import os
    cwd = value.get("cwd") or str(project_root or os.getcwd())
    root = project_root or os.environ.get("SYNAPSE_PROJECT_ROOT") or cwd
    payload = {key: item for key, item in value.items() if key not in {"tool_name", "tool_input", "cwd"}}
    payload["cwd"] = cwd
    return {"schema": "synapse-host-event/1", "event": event,
            "project_root": str(root), "source": "trusted-host",
            "tool": {"name": value.get("tool_name", "Read"), "input": value.get("tool_input") or {}},
            "payload": payload}


def _allowed_output(value):
    if not value.strip():
        return True
    row = json.loads(value)
    return row.get("schema") == "synapse-host-decision/1" and row.get("decision") == "allow"

class DataTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        self.root = t / 'proj'
        (self.root / 'modules' / 'data' / 'tools').mkdir(parents=True)
        shutil.copy(HERE / 'tools' / 'data.py', self.root / 'modules' / 'data' / 'tools' / 'data.py')
        copy_tools('knowledge/tools', self.root / 'knowledge' / 'tools')
        (self.root / 'knowledge' / 'decisions').mkdir(parents=True)
        copy_tools('.synapse/hooks', self.root / '.synapse' / 'hooks')
        shutil.copyfile(TPL / '.synapse' / 'host_protocol.py', self.root / '.synapse' / 'host_protocol.py')
        self.private = t / 'someone-private'                         # 假的用户级隐私禁区（在项目外）
        self.private.mkdir()
        (self.private / 'secret.txt').write_text('x' * 5000, encoding='utf-8')
        self.privacy = t / 'privacy_guard.json'
        self.privacy.write_text(json.dumps({'deny_paths': [str(self.private)]}), encoding='utf-8')
        self.pj = {'name': '示例', 'slug': 'demo', 'python': sys.executable, 'guard': {'deny_paths': []},
                   'modules': {'data': {'version': '1.0.0', 'config': {'roots': ['.', str(t)], 'no_manifest_gb': 0.000001, 'budget_s': 30,
                                                                       'scan_scheduled_tasks': False, 'ref_roots': ['.']}}}}
        self.save()
        self.env = dict(os.environ, DATA_PRIVACY_CONFIG=str(self.privacy), PYTHONIOENCODING='utf-8')

    def tearDown(self):
        self.tmp.cleanup()

    def save(self):
        (self.root / 'project.json').write_text(json.dumps(self.pj, ensure_ascii=False), encoding='utf-8')

    def run_data(self, *args, env=None, stdin=None):
        e = dict(self.env, **(env or {}))
        p = subprocess.run([sys.executable, '-I', str(self.root / 'modules' / 'data' / 'tools' / 'data.py'), *args], capture_output=True,
                           env=e, timeout=120, cwd=str(self.root), input=stdin.encode('utf-8') if stdin else None)
        return p.returncode, p.stdout.decode('utf-8', 'replace') + p.stderr.decode('utf-8', 'replace')

    def report(self, today=None):
        rc, out = self.run_data('report', '--json', env={'DATA_TODAY': today} if today else None)
        self.assertEqual(rc, 0, out)
        return {(x.get('id') or x['path']): x for x in json.loads(out)['items']}

    def new(self, d, *extra):
        rc, out = self.run_data('new', d, *extra)
        self.assertEqual(rc, 0, out)
        return out

    def test_check_new_does_not_create_reports(self):
        for args in [('--brief',), ()]:
            rc, out = self.run_data('check-new', *args)
            self.assertIn(rc, (0, 1), out)
            self.assertFalse((self.root / 'ops' / 'data').exists(), out)

    def test_launcher_only_delegates_to_confirmed_entry(self):
        mod = self.load_inproc()
        path = self.root / "例子's" / 'unit.delete.ps1'
        script = mod.delete_launcher('unit', path)
        self.assertIn('& $call.python -I -B $call.tool delete-run $call.id', script)
        self.assertIn('exit $status', script)
        self.assertIn('Test-Path -LiteralPath', script)
        self.assertNotIn('Remove-Item', script)
        self.assertNotIn('confirm-delete', script)
        data = script.split("ConvertFrom-Json -InputObject '", 1)[1].splitlines()[0]
        call = json.loads(data[:-1].replace("''", "'"))
        self.assertEqual(call['launcher'], str(path))
        self.assertEqual(call['tool'], mod.__file__)
        rc, out = self.run_data('delete-run', 'unit', '--dry-run')
        self.assertNotEqual(rc, 0)
        self.assertIn('没有用户打字确认', out)

    def test_lifecycle_codes(self):
        self.new('scratch/run-a', '--purpose', '临时结果', '--tier', 'scratch', '--access', 'open', '--regenerable', 'yes', '--not-unique')
        f = self.root / 'scratch' / 'run-a' / 'r.bin'
        f.write_bytes(b'0' * 2048)
        old = time.time() - 20 * 86400
        os.utime(f, (old, old))
        soon = (date.today() + timedelta(days=5)).isoformat()
        self.new('data/originals', '--purpose', '唯一原件', '--tier', 'hot', '--access', 'open', '--regenerable', 'no', '--unique-copy',
                 '--retention', 'expires', '--expires', soon)
        (self.root / 'data' / 'originals' / 'a.dat').write_bytes(b'1' * 100)
        man = json.loads((self.root / 'scratch' / 'run-a' / '_DATA.json').read_text(encoding='utf-8'))
        self.assertTrue(man['id'].startswith('demo-run-a-') and man['created_by']['agent'] and man['project'] == 'demo')
        items = self.report()
        a = items[man['id']]
        self.assertIn('expired', a['codes'])
        o = next(x for x in items.values() if x['path'].endswith('data/originals'))
        self.assertIn('unique_expiring', o['codes'])
        self.assertIn('under_copies', o['codes'])
        rc, out = self.run_data('candidates')
        tsv = next((self.root / 'ops' / 'data').glob('candidates_*.tsv')).read_text(encoding='utf-8')
        self.assertIn('run-a', tsv)
        self.assertNotIn('originals', tsv)                                  # 唯一副本不进删除候选
        self.assertTrue((self.root / 'ops' / 'data' / 'SUMMARY.md').read_text(encoding='utf-8').index('### 高')
                        < (self.root / 'ops' / 'data' / 'SUMMARY.md').read_text(encoding='utf-8').index('### 候选'))
        rc, out = self.run_data('delete-plan', man['id'])
        self.assertEqual(rc, 0, out)
        launcher = self.root / 'ops' / 'data' / 'delete' / f"{man['id']}.delete.ps1"
        ps = launcher.read_text(encoding='utf-8-sig')
        self.assertEqual([line.strip() for line in ps.splitlines() if line.lstrip().startswith('&')],
                         ['& $call.python -I -B $call.tool delete-run $call.id'])
        self.assertIn('exit $status', ps)
        self.assertNotIn('remove-item', ps.casefold())
        self.assertNotIn('confirm-delete', ps.casefold())
        self.assertNotIn('-recurse', ps.casefold())
        payload = ps.split("ConvertFrom-Json -InputObject '", 1)[1].splitlines()[0]
        call = json.loads(payload[:-1].replace("''", "'"))
        self.assertEqual(call['id'], man['id'])
        self.assertEqual(Path(call['launcher']), launcher.resolve())
        self.assertEqual(Path(call['tool']), (self.root / 'modules/data/tools/data.py').resolve())
        rc, out = self.run_data('delete-run', man['id'], '--dry-run')
        self.assertEqual(rc, 2, out)
        self.assertIn('没有用户打字确认', out)
        self.assertEqual(f.read_bytes(), b'0' * 2048)
        self.assertEqual((self.root / 'data' / 'originals' / 'a.dat').read_bytes(), b'1' * 100)

    def test_deny_guarded_not_traversed_and_privacy_excluded(self):
        self.new('data/private-notes', '--purpose', '个人记录', '--tier', 'hot', '--access', 'deny', '--regenerable', 'no', '--unique-copy')
        (self.root / 'data' / 'private-notes' / 'n.txt').write_text('内容' * 1000, encoding='utf-8')
        self.new('data/stats-only', '--purpose', '只统计', '--tier', 'cold', '--access', 'metadata_only', '--regenerable', 'costly', '--not-unique')
        (self.root / 'data' / 'stats-only' / 'big.bin').write_bytes(b'2' * 4096)
        pj = json.loads((self.root / 'project.json').read_text(encoding='utf-8'))
        dp = [x.replace('\\', '/') for x in pj['guard']['deny_paths']]
        self.assertTrue(any(x.endswith('data/private-notes') for x in dp) and any(x.endswith('data/stats-only') for x in dp))
        items = self.report()
        deny = next(x for x in items.values() if x['path'].endswith('private-notes'))
        self.assertIsNone(deny['bytes'])                                     # 没进去统计
        self.assertEqual(next(x for x in items.values() if x['path'].endswith('stats-only'))['bytes'], 4096)
        cache = json.loads((self.root / 'ops' / 'data' / 'cache.json').read_text(encoding='utf-8'))
        self.assertFalse(any('private-notes' in k for k in cache))
        self.assertFalse(any('someone-private' in x['path'] for x in items.values()))     # 用户级隐私禁区不进报告
        self.assertFalse(any('someone-private' in k for k in cache))
        # 守卫真的拦：Read 和 shell 列目录都拒绝
        ev = {'tool_name': 'Read', 'tool_input': {'file_path': str(self.root / 'data' / 'private-notes' / 'n.txt')}, 'cwd': str(self.root)}
        p = subprocess.run([sys.executable, '-I', str(self.root / '.synapse' / 'hooks' / 'guard.py'), '--config', str(self.root / 'project.json')],
                           input=json.dumps(_host_event(ev, project_root=self.root)).encode('utf-8'), capture_output=True, timeout=30)
        self.assertIn('deny', p.stdout.decode('utf-8'))
        ev = {'tool_name': 'Bash', 'tool_input': {'command': 'ls data/stats-only'}, 'cwd': str(self.root)}
        p = subprocess.run([sys.executable, '-I', str(self.root / '.synapse' / 'hooks' / 'guard.py'), '--config', str(self.root / 'project.json')],
                           input=json.dumps(_host_event(ev, project_root=self.root)).encode('utf-8'), capture_output=True, timeout=30)
        self.assertIn('deny', p.stdout.decode('utf-8'))

    def test_draft_confirm_refs_and_hook(self):
        d = self.root / 'exports'
        d.mkdir()
        (d / 'x.csv').write_text('a,b\n' * 1000, encoding='utf-8')
        (self.root / 'tools').mkdir()
        (self.root / 'tools' / 'make_export.py').write_text('OUT = "exports/x.csv"\n', encoding='utf-8')
        items = self.report()
        self.assertIn('no_manifest', next(x for x in items.values() if x['path'].endswith('/exports'))['codes'])
        rc, out = self.run_data('refs', str(d))
        self.assertIn('make_export.py', out)
        rc, out = self.run_data('draft')
        self.assertEqual(rc, 0, out)
        drafts = list((self.root / 'ops' / 'data' / 'drafts').glob('*.json'))
        dm = json.loads(drafts[0].read_text(encoding='utf-8'))
        self.assertEqual((dm['rule'], dm['access'], dm['regenerable']), ('produced-by-script', 'open', 'yes'))   # 脚本往里写：按产物判
        self.assertIn('make_export.py', dm['basis']['access'])
        self.assertFalse((d / '_DATA.json').exists())                       # 草稿不写进数据目录
        self.assertTrue((self.root / 'ops' / 'data' / 'drafts' / 'BATCH-01.md').is_file())
        self.assertNotIn('basis_insufficient', dm)
        rc, out = self.run_data('confirm', dm['id'], '--set', 'purpose=导出给下游的表')
        self.assertEqual(rc, 0, out)
        man = json.loads((d / '_DATA.json').read_text(encoding='utf-8'))
        self.assertIn('make_export.py', man['basis']['access'])
        rc, out = self.run_data('update', man['id'], '--set', 'access=deny')   # 收紧不用证据
        self.assertEqual(rc, 0, out)
        rc, out = self.run_data('update', man['id'], '--set', 'access=open')
        self.assertIn('--evidence', out)                                    # 再放开要写证据
        self.assertEqual(json.loads((d / '_DATA.json').read_text(encoding='utf-8'))['last_verified'], date.today().isoformat())
        (self.root / 'scratch').mkdir()
        ev = {'tool_name': 'Bash', 'tool_input': {'command': 'mkdir scratch/new-run'}, 'cwd': str(self.root)}
        (self.root / 'scratch' / 'new-run').mkdir()
        rc, out = self.run_data('hook', stdin=json.dumps(_host_event(ev, event='tool.after', project_root=self.root)))
        self.assertIn('没有清单', out)
        rc, out = self.run_data('check-new', '--brief')
        self.assertIn('scratch', out)

    def test_other_codes(self):
        self.new('data/a', '--purpose', '有预算', '--tier', 'hot', '--access', 'open', '--regenerable', 'yes', '--not-unique')
        m = json.loads((self.root / 'data' / 'a' / '_DATA.json').read_text(encoding='utf-8'))
        m.update(size_budget_gb=0.000000001, managed_by={'name': '清理任务', 'success_stamp': 'ops/cleaner.ok', 'max_age_hours': 1},
                 last_verified='2020-01-01')
        (self.root / 'data' / 'a' / '_DATA.json').write_text(json.dumps(m, ensure_ascii=False), encoding='utf-8')
        (self.root / 'data' / 'a' / 'f.bin').write_bytes(b'9' * 100)
        shutil.copytree(self.root / 'data' / 'a', self.root / 'data' / 'a-copy')           # 同一个 id 出现两处
        (self.root / 'data' / 'bad').mkdir()
        (self.root / 'data' / 'bad' / '_DATA.json').write_text('{"purpose": "缺字段"}', encoding='utf-8')
        (self.root / 'data' / 'lonely').mkdir()
        self.run_data('new', 'data/lonely', '--purpose', '没人用', '--tier', 'cold', '--access', 'open', '--regenerable', 'costly', '--not-unique')
        f = self.root / 'data' / 'lonely' / 'old.bin'
        f.write_bytes(b'7' * 10)
        os.utime(f, (time.time() - 90 * 86400,) * 2)
        items = self.report()
        a = [x for x in items.values() if x['path'].endswith(('data/a', 'data/a-copy'))]
        codes = set(a[0]['codes'])
        self.assertTrue({'over_budget', 'managed_stalled', 'review_overdue', 'moved'} <= codes, codes)
        self.assertIn('invalid_manifest', next(x for x in items.values() if x['path'].endswith('data/bad'))['codes'])
        self.assertIn('orphan_hint', next(x for x in items.values() if x['path'].endswith('data/lonely'))['codes'])

    def test_rule_stale_after_withdraw_and_kb_status(self):
        sys.path.insert(0, str(self.root / 'knowledge' / 'tools'))
        try:
            import importlib
            dec = importlib.import_module('decisions')
            importlib.reload(dec)
            r = dec.decide(self.root / 'knowledge', topic='data/keep', new_topic='保留期', title='原始数据保留到验收', authority='user', quote='留到验收')
        finally:
            sys.path.pop(0)
        self.new('data/raw', '--purpose', '原始数据', '--tier', 'hot', '--access', 'open', '--regenerable', 'no', '--not-unique',
                 '--retention', 'follows_decision', '--decision', r['id'])
        items = self.report()
        raw = next(x for x in items.values() if x['path'].endswith('data/raw'))
        self.assertNotIn('rule_stale', raw['codes'])
        p = subprocess.run([sys.executable, '-I', str(self.root / 'knowledge' / 'tools' / 'kb.py'), 'withdraw', r['id'], '--reason', '验收改期',
                            '--authority', 'user', '--quote', '先不按验收算'], capture_output=True, timeout=60, cwd=str(self.root))
        self.assertEqual(p.returncode, 0, p.stderr.decode('utf-8', 'replace'))
        p = subprocess.run([sys.executable, '-I', str(self.root / 'knowledge' / 'tools' / 'kb.py'), 'triage'], capture_output=True, timeout=60)
        self.assertIn('data_rule_stale', p.stdout.decode('utf-8'))
        items = self.report()
        raw = next(x for x in items.values() if x['path'].endswith('data/raw'))
        self.assertIn('rule_stale', raw['codes'])
        p = subprocess.run([sys.executable, '-I', str(self.root / 'knowledge' / 'tools' / 'kb.py'), 'status', f'data:{raw["id"]}'],
                           capture_output=True, timeout=60)
        self.assertIn('rule_stale', p.stdout.decode('utf-8'))

    @unittest.skipUnless(os.name == 'nt', 'junction 只在 Windows 上有')
    def test_junction_not_traversed(self):
        """Python 3.10 上 DirEntry.is_dir(follow_symlinks=False) 对 junction 返回 True；扫描器要按 reparse 属性位判断，不进去。"""
        target = Path(self.tmp.name) / 'elsewhere'                       # junction 的目标：在扫描根之外
        (target / 'deep').mkdir(parents=True)
        (target / 'deep' / 'big.bin').write_bytes(b'9' * 300_000)
        (target / '_DATA.json').write_text(json.dumps({'id': 'should-not-be-seen'}), encoding='utf-8')
        self.pj['modules']['data']['config']['roots'] = ['.']
        self.save()
        (self.root / 'data').mkdir()
        (self.root / 'data' / 'own.bin').write_bytes(b'1' * 2_000_000)
        link = self.root / 'data' / 'linked'
        p = subprocess.run(['cmd', '/c', 'mklink', '/J', str(link), str(target)], capture_output=True)
        if p.returncode != 0:
            self.skipTest('建不了 junction：' + p.stdout.decode('mbcs', 'replace'))
        with os.scandir(self.root / 'data') as it:
            e = next(x for x in it if x.name == 'linked')
        if sys.version_info < (3, 12):
            self.assertTrue(e.is_dir(follow_symlinks=False))              # 3.10 的坑：junction 也算目录
        rc, out = self.run_data('report', '--json')
        self.assertEqual(rc, 0, out)
        res = json.loads(out)
        self.assertFalse([x for x in res['items'] if 'linked' in x['path'] or 'elsewhere' in x['path']], out)
        d = next(x for x in res['items'] if x['path'].endswith('/data'))
        self.assertEqual(d['bytes'], 2_000_000)                            # junction 目标里的 300 KB 没算进来
        rc, out = self.run_data('check-new', '--days', '1')
        self.assertNotIn('elsewhere', out)
        rc, out = self.run_data('refs', 'data')
        self.assertEqual(rc, 0, out)
        p = subprocess.run(['cmd', '/c', 'rmdir', str(link)], capture_output=True)      # 只拆 junction 本身，目标不动
        self.assertTrue((target / 'deep' / 'big.bin').is_file())

    def test_draft_ids_unique_and_no_overwrite(self):
        """不同路径下同名的目录（每个 worktree 都有的 android）草稿 id 不同；重名时不覆盖，报出来。"""
        for w in ('a', 'b', 'c'):
            d = self.root / 'wt' / w / 'android'
            d.mkdir(parents=True)
            (d / 'build.bin').write_bytes(b'x' * 2_000_000)
        self.pj['modules']['data']['config'].update(roots=['.'], no_manifest_gb=0.001)
        self.save()
        self.report()
        rc, out = self.run_data('draft')
        self.assertEqual(rc, 0, out)
        drafts = list((self.root / 'ops' / 'data' / 'drafts').glob('*android*.json'))
        self.assertEqual(len(drafts), 3, out)
        targets = {json.loads(f.read_text(encoding='utf-8'))['draft_target'] for f in drafts}
        self.assertEqual(len(targets), 3)
        f0 = drafts[0]
        m0 = json.loads(f0.read_text(encoding='utf-8'))
        m0['draft_target'] = (self.root / 'somewhere-else').as_posix()        # 假装同名草稿指向别的目录
        f0.write_text(json.dumps(m0, ensure_ascii=False), encoding='utf-8')
        rc, out = self.run_data('draft')
        self.assertIn('重名没写 1 份', out)
        self.assertEqual(json.loads(f0.read_text(encoding='utf-8'))['draft_target'], m0['draft_target'])   # 没被覆盖

    def load_inproc(self):
        """在本进程里加载临时项目里的 data.py（ROOT 跟着文件位置走），好数每个目录被 scandir 了几次。"""
        import importlib.util
        os.environ.update(self.env)
        spec = importlib.util.spec_from_file_location(f'data_under_test_{id(self)}', self.root / 'modules' / 'data' / 'tools' / 'data.py')
        mod = importlib.util.module_from_spec(spec)
        keep = sys.dont_write_bytecode
        sys.dont_write_bytecode = True
        try:
            spec.loader.exec_module(mod)
        finally:
            sys.dont_write_bytecode = keep
        return mod

    def deep_tree(self, depth=6, fan=3):
        base = self.root / 'big'
        n = 0
        stack = [(base, 0)]
        while stack:
            d, k = stack.pop()
            d.mkdir(parents=True, exist_ok=True)
            n += 1
            (d / 'f.bin').write_bytes(b'z' * 100)
            if k < depth:
                stack += [(d / f's{i}', k + 1) for i in range(fan)]
        return n

    def test_single_pass_each_dir_scanned_once(self):
        n = self.deep_tree()
        self.pj['modules']['data']['config'].update(roots=['.'], max_depth=4, no_manifest_gb=0.0000001)
        self.save()
        mod = self.load_inproc()
        res = mod.report(budget_s=120)
        self.assertTrue(res['complete'])
        big = {k: v for k, v in mod.SCAN_COUNT.items() if '/big' in k}
        self.assertEqual(len(big), n)                                    # 每个目录都走到了
        self.assertEqual(max(mod.SCAN_COUNT.values()), 1)                # 每个目录只 scandir 一次
        done = json.loads((self.root / 'ops' / 'data' / 'scan_state.json').read_text(encoding='utf-8'))['done']
        top = done[mod.key(self.root / 'big')]['stats']
        self.assertEqual(top['bytes'], 100 * n)                          # 自底向上累加的总数对
        self.assertEqual(top['files'], n)

    def test_budget_checkpoint_and_resume(self):
        n = self.deep_tree()
        self.pj['modules']['data']['config'].update(roots=['.'], max_depth=4, no_manifest_gb=0.0000001)
        self.save()
        mod = self.load_inproc()
        runs, res = 0, {'complete': False}
        while not res['complete'] and runs < 50:
            res = mod.report(budget_s=0.0001)                               # 几乎没有时间：每次走一小段就记断点
            runs += 1
            if not res['complete']:
                self.assertTrue(res['checkpoint'] and res['checkpoint']['path'])
                state = json.loads((self.root / 'ops' / 'data' / 'scan_state.json').read_text(encoding='utf-8'))
                self.assertFalse(state['complete'])
        self.assertTrue(res['complete'], f'{runs} 次还没走完')
        self.assertGreater(runs, 2)                                      # 确实是分几次接着走完的
        self.assertTrue(res['resumed'])
        self.assertEqual(max(v for k, v in mod.SCAN_COUNT.items() if '/big' in k), 1)    # 续扫不重走已走过的
        done = json.loads((self.root / 'ops' / 'data' / 'scan_state.json').read_text(encoding='utf-8'))['done']
        self.assertEqual(done[mod.key(self.root / 'big')]['stats']['bytes'], 100 * n)

    def wide_tree(self, a, b, c):
        n = 0
        for i in range(a):
            for j in range(b):
                for k in range(c):
                    d = self.root / 'wide' / f'a{i}' / f'b{j}' / f'c{k}'
                    d.mkdir(parents=True)
                    (d / 'x.bin').write_bytes(b'w' * 300)
                    n += 1
        return n

    def test_report_time_near_linear(self):
        """出报告（给 no_manifest 去重）不能是平方级：目录数翻 4 倍，耗时不能翻 16 倍。"""
        self.pj['modules']['data']['config'].update(roots=['.'], max_depth=4, no_manifest_gb=0.0000001, orphan_days=100000)
        self.save()
        mod = self.load_inproc()
        times = []
        for a, b, c in ((5, 8, 8), (10, 16, 8)):                     # 320 和 1280 个叶子目录，全都过门槛
            base = self.root / 'wide'
            if base.exists():
                os.replace(base, self.root / f'wide-old-{len(times)}')
                self.pj['guard']['deny_paths'] = [str(self.root / f'wide-old-{i}') for i in range(len(times) + 1)]
                self.save()
            n = self.wide_tree(a, b, c)
            best = None
            for _ in range(2):                                        # 各跑两遍取快的，少受机器忙闲影响
                t = time.perf_counter()
                res = mod.report(budget_s=300)
                best = min(best or 1e9, time.perf_counter() - t)
            times.append(best)
            self.assertTrue(res['complete'])
            self.assertEqual(sum(1 for x in res['items'] if '/wide/' in x['path'] and 'no_manifest' in x['codes']), n)
        self.assertLess(times[1], times[0] * 10, f'320 个 {times[0]:.2f}s，1280 个 {times[1]:.2f}s')

    def test_priority_is_really_lowered_and_reported(self):
        rc, out = self.run_data('report', '--json')
        res = json.loads(out)
        if os.name == 'nt':
            self.assertEqual(res['priority'], 'BelowNormal', res['priority'])
        else:
            self.assertTrue(res['priority'].startswith('nice'))
        self.assertIn('进程优先级', (self.root / 'ops' / 'data' / 'SUMMARY.md').read_text(encoding='utf-8'))

    def test_refs_skip_reports_logs_and_own_output(self):
        (self.root / 'data' / 'runs').mkdir(parents=True)
        (self.root / 'data' / 'runs' / 'r.bin').write_bytes(b'r' * 10)
        self.pj['modules']['data']['config']['roots'] = ['.']
        self.save()
        (self.root / 'tools').mkdir()
        (self.root / 'tools' / 'make.py').write_text('OUT = "data/runs"\n', encoding='utf-8')             # 真的使用者
        (self.root / 'logs').mkdir()
        (self.root / 'logs' / 'today.txt').write_text('wrote data/runs ok\n', encoding='utf-8')             # 日志
        old = self.root / 'notes' / 'scan-copy'                                                            # 扫描器报告被拷到了别处
        old.mkdir(parents=True)
        (old / 'report.json').write_text(json.dumps({'items': [{'path': 'data/runs', 'path_key': 'x'}]}), encoding='utf-8')
        (old / 'SUMMARY.md').write_text('# 数据目录摘要\n- data/runs\n', encoding='utf-8')
        (self.root / 'notes' / 'BATCH-01.md').write_text('# 清单草稿 第 1 批\n| data/runs |\n', encoding='utf-8')
        rc, out = self.run_data('refs', 'data/runs')
        self.assertEqual(rc, 0, out)
        self.assertIn('tools/make.py', out)
        for bad in ('logs/today.txt', 'scan-copy', 'BATCH-01'):
            self.assertNotIn(bad, out)
        self.pj['modules']['data']['config']['ref_exclude'] = []                                          # 可以配：不排除日志
        self.save()
        rc, out = self.run_data('refs', 'data/runs')
        self.assertIn('logs/today.txt', out)
        self.assertNotIn('scan-copy', out)                                                                # 自己的报告照样不算

    def test_auto_classifies_and_writes_with_safety_floor(self):
        """智能体用 auto：按规则表判定并直接写清单；凭据一律 deny；依据不足按保守值写并进报告；禁区不碰；降级要证据。"""
        def put(rel, files):
            d = self.root / rel
            d.mkdir(parents=True, exist_ok=True)
            for n, size in files:
                (d / n).write_bytes(b'q' * size)
            return d
        put('wt/a/android', [(f'C{i}.class', 50_000) for i in range(30)] + [('app.apk', 300_000)])
        put('installers', [('tool-setup.msi', 2_000_000)])
        put('logs', [(f'run{i}.log', 50_000) for i in range(10)])
        put('secrets', [('readme.txt', 200_000)])                        # 名字就是凭据
        put('stuff', [('notes.txt', 300_000), ('id_rsa', 2_000)])        # 只有一个私钥文件也算凭据
        put('billing', [('2026-11.csv', 300_000)])
        put('archive', [('2019.tar', 400_000)])
        put('mystery', [('blob.dat', 500_000)])
        put('denied-by-project', [('x.bin', 500_000)])
        put('config/tokens', [('gh.json', 500)])                         # 很小的凭据目录也要出清单
        put('cfg', [('settings.yaml', 300), ('deploy.pem', 300)])       # 名字看不出来、很小，但有私钥文件
        put('web/node_modules/left-pad', [('index.js', 400_000)])        # 包缓存里的包：按 node_modules 整个判
        put('.runtime/user', [('state.db', 400_000)])                    # 路径规则（扫描根下面一层也认）
        self.pj['guard']['deny_paths'] = [str(self.root / 'denied-by-project')]
        self.pj['modules']['data']['config'].update(roots=['.', str(self.private.parent)], no_manifest_gb=0.0001)
        self.save()
        rc, out = self.run_data('auto')
        self.assertEqual(rc, 0, out)

        def man(rel):
            f = self.root / rel / '_DATA.json'
            return json.loads(f.read_text(encoding='utf-8')) if f.is_file() else None
        android = man('wt/a/android')
        self.assertEqual((android['rule'], android['access'], android['regenerable'], android['unique_copy']), ('build-output', 'open', 'yes', False))
        self.assertEqual(man('installers')['rule'], 'installer')
        self.assertEqual(man('logs')['rule'], 'logs')
        self.assertEqual(man('web/node_modules')['rule'], 'package-cache')
        self.assertIsNone(man('web/node_modules/left-pad'))
        for rel in ('secrets', 'stuff', 'config/tokens', 'cfg', '.runtime/user'):
            m = man(rel)
            self.assertEqual((m['access'], m['sensitivity']), ('deny', 'credential'), rel)
        b = man('billing')
        self.assertEqual((b['regenerable'], b['unique_copy'], b['legal_hold'], b['retention']['rule'], b['access']), ('no', True, True, 'forever', 'metadata_only'))
        self.assertEqual((man('archive')['unique_copy'], man('archive')['retention']['rule']), (True, 'forever'))
        m = man('mystery')
        self.assertEqual((m['access'], m['unique_copy'], m['retention']['rule'], m['basis_insufficient']), ('deny', True, 'review', True))
        for m in (android, b, man('mystery')):
            self.assertTrue(all(m['basis'].get(k) for k in ('access', 'tier', 'regenerable', 'unique_copy', 'retention')))   # 每项都有依据
        self.assertIsNone(man('denied-by-project'))                       # 项目禁区：不写
        self.assertFalse((self.private / '_DATA.json').exists())          # 用户级隐私禁区：不写
        self.assertFalse(list((self.root / 'ops' / 'data' / 'drafts').glob('*someone-private*')))
        summary = (self.root / 'ops' / 'data' / 'SUMMARY.md').read_text(encoding='utf-8')
        self.assertIn('依据不足、按保守值处理', summary)
        self.assertIn('mystery', summary.split('依据不足、按保守值处理')[1])
        dp = [x.replace('\\', '/') for x in json.loads((self.root / 'project.json').read_text(encoding='utf-8'))['guard']['deny_paths']]
        self.assertTrue(any(x.endswith('/secrets') for x in dp) and any(x.endswith('/mystery') for x in dp))
        rc, out = self.run_data('update', man('secrets')['id'], '--set', 'access=open', '--evidence', '里面只是说明文字')
        self.assertNotEqual(rc, 0)
        self.assertIn('凭据', out)                                         # 凭据类不许降
        mid = man('mystery')['id']
        rc, out = self.run_data('update', mid, '--set', 'access=open')
        self.assertIn('--evidence', out)                                   # 降级要证据
        rc, out = self.run_data('update', mid, '--set', 'access=open', '--set', 'purpose=渲染缓存', '--set', 'regenerable=yes',
                                '--set', 'unique_copy=false', '--evidence', 'tools/render.py 每次重新生成 blob.dat')
        self.assertEqual(rc, 0, out)
        m = man('mystery')
        self.assertEqual(m['access'], 'open')
        self.assertNotIn('basis_insufficient', m)
        self.assertIn('render.py', m['basis']['access'])
        dp = [x.replace('\\', '/') for x in json.loads((self.root / 'project.json').read_text(encoding='utf-8'))['guard']['deny_paths']]
        self.assertFalse(any(x.endswith('/mystery') for x in dp))       # 降成 open 后守卫里撤掉
        rc, out = self.run_data('rules')
        self.assertIn('credential', out)

    def test_project_override_for_credentials(self):
        """凭据缺省 deny；project.json 声明覆盖并写决定 id 才生效；用户级隐私禁区和项目 deny_paths 不受影响；项目根不出清单。"""
        for rel, n in (('conf/secrets', 'api.json'), ('locked/keys', 'a.pem')):
            (self.root / rel).mkdir(parents=True)
            (self.root / rel / n).write_bytes(b's' * 300)
        (self.private / 'id_rsa').write_bytes(b'k' * 300)                # 用户级隐私禁区里也放一个凭据
        self.pj['guard']['deny_paths'] = [str(self.root / 'locked')]
        self.pj['modules']['data']['config'].update(no_manifest_gb=0.0001)
        self.save()
        sec = self.root / 'conf' / 'secrets' / '_DATA.json'
        self.run_data('auto')
        self.assertEqual(json.loads(sec.read_text(encoding='utf-8'))['access'], 'deny')
        self.assertFalse((self.root / '_DATA.json').exists())              # 项目根不是数据目录
        self.pj['data'] = {'credential_access': 'open'}                   # 没写决定 id：不生效
        self.save()
        rc, out = self.run_data('auto')
        self.assertIn('没写依据的决定 id', out)
        self.assertEqual(json.loads(sec.read_text(encoding='utf-8'))['access'], 'deny')
        rc, out = self.run_data('check-new', '--brief')
        self.assertIn('没写依据的决定 id', out)
        self.pj['data']['credential_access_decision'] = 'd-20990101-000000-nope'          # 知识库里没有的决定：不生效
        self.save()
        rc, out = self.run_data('auto')
        self.assertIn('找不到', out)
        self.assertEqual(json.loads(sec.read_text(encoding='utf-8'))['access'], 'deny')
        p = subprocess.run([sys.executable, '-X', 'utf8', str(self.root / 'knowledge' / 'tools' / 'kb.py'), 'decide', '--topic', 'data/cred',
                            '--new-topic', '凭据目录', '--title', '本项目凭据目录可读', '--authority', 'user', '--quote', '这个项目里的可以读'],
                           capture_output=True, cwd=str(self.root), env=self.env)
        did = json.loads(p.stdout.decode('utf-8'))['id']
        self.pj['data']['credential_access_decision'] = did
        self.save()
        rc, out = self.run_data('auto')
        m = json.loads(sec.read_text(encoding='utf-8'))
        self.assertEqual(m['access'], 'open', out)
        self.assertIn(f'项目覆盖：{did}', m['basis']['access'])
        self.assertFalse((self.root / 'knowledge' / 'tools' / '_DATA.json').exists())   # 工具目录不是数据目录
        self.assertFalse((self.root / 'locked' / 'keys' / '_DATA.json').exists())       # 项目 deny_paths：不受覆盖影响
        self.assertFalse((self.private / '_DATA.json').exists())                         # 用户级隐私禁区：不受覆盖影响
        self.pj.pop('data')                                               # 撤掉覆盖：放开过的收紧回缺省
        self.save()
        rc, out = self.run_data('auto')
        self.assertEqual(json.loads(sec.read_text(encoding='utf-8'))['access'], 'deny', out)

    @unittest.skipUnless(os.name == 'nt' and shutil.which('icacls'), '要 Windows 的 icacls 来造只读目录')
    def test_readonly_and_unreadable_dirs(self):
        """写不进清单的目录不让 auto 退出：缺省集中存到 ops/data/manifests/；读不了的目录扫描跳过并列出来。测试自己改 ACL，测完恢复。"""
        user = os.environ.get('USERNAME', '')
        ro, nr = self.root / 'frozen' / 'payload', self.root / 'sealed'
        ro.mkdir(parents=True)
        (ro / 'v1.apk').write_bytes(b'a' * 500_000)
        (nr / 'inner').mkdir(parents=True)
        (nr / 'inner' / 'x.bin').write_bytes(b'b' * 500_000)
        self.pj['modules']['data']['config'].update(roots=['.'], no_manifest_gb=0.0001)
        self.save()
        subprocess.run(['icacls', str(ro), '/deny', f'{user}:(AD,WD)'], capture_output=True, check=True)
        subprocess.run(['icacls', str(nr), '/deny', f'{user}:(RD)'], capture_output=True, check=True)
        try:
            rc, out = self.run_data('auto')
            self.assertEqual(rc, 0, out)
            self.assertFalse((ro / '_DATA.json').exists())
            cen = list((self.root / 'ops' / 'data' / 'manifests').glob('*.json'))
            self.assertTrue(cen and 'frozen/payload' in cen[0].read_text(encoding='utf-8'), out)
            res = json.loads((self.root / 'ops' / 'data' / 'report.json').read_text(encoding='utf-8'))
            self.assertTrue(any(p.endswith('frozen/payload') for p in res['central']))
            self.assertTrue(any('sealed' in p for p, _ in res['unreadable']))
            summary = (self.root / 'ops' / 'data' / 'SUMMARY.md').read_text(encoding='utf-8')
            self.assertIn('清单集中存放（目录只读）', summary)
            self.assertIn('读不了的目录（权限）', summary)
            rc, out = self.run_data('report', '--json')
            items = json.loads(out)['items']
            self.assertFalse([x for x in items if 'no_manifest' in x['codes'] and x['path'].endswith('frozen/payload')])   # 按路径认出集中存放的清单
            self.pj['modules']['data']['config']['readonly_manifests'] = 'skip'
            self.save()
            ro2 = self.root / 'frozen2' / 'payload'
            ro2.mkdir(parents=True)
            (ro2 / 'v2.apk').write_bytes(b'c' * 500_000)
            subprocess.run(['icacls', str(ro2), '/deny', f'{user}:(AD,WD)'], capture_output=True, check=True)
            rc, out = self.run_data('auto')
            self.assertEqual(rc, 0, out)
            res = json.loads((self.root / 'ops' / 'data' / 'report.json').read_text(encoding='utf-8'))
            self.assertTrue(any(x['path'].endswith('frozen2/payload') for x in res['unwritable']), out)
        finally:
            for d in (ro, nr, self.root / 'frozen2' / 'payload'):
                if d.exists():
                    subprocess.run(['icacls', str(d), '/remove:d', user], capture_output=True)

    def test_stronger_inference(self):
        """标记文件、WAL 段、扩展名字节占比、git 仓库、写它的脚本、冷目录、同名同大小互为副本：每条都写依据。"""
        def put(rel, files, age=0):
            d = self.root / rel
            d.mkdir(parents=True, exist_ok=True)
            for n, size in files:
                (d / n).write_bytes(b'q' * size)
                if age:
                    t = time.time() - age * 86400
                    os.utime(d / n, (t, t))
        put('pg/clusterA', [('PG_VERSION', 3), ('pg_hba.conf', 2000), ('data.0', 400_000)])
        put('walarc', [(f'0000000100000000000000{i:02X}', 100_000) for i in range(5)])
        put('vmstore', [('disk.vhdx', 900_000), ('notes.txt', 100)])               # 按字节占比
        put('wt/feature', [('.git', 50), ('a.py', 100_000), ('b.py', 100_000)])
        put('runs/out-17', [('r.dat', 400_000)])
        (self.root / 'tools').mkdir()
        (self.root / 'tools' / 'make.ps1').write_text('Copy-Item x -Destination runs/out-17\n', encoding='utf-8')
        put('cold-stuff', [('blob.dat', 400_000)], age=800)
        for k in ('m1', 'm2'):
            put(f'mirror/{k}/ds', [('part.dat', 400_000)])
        self.pj['modules']['data']['config'].update(roots=['.'], no_manifest_gb=0.0001)
        self.save()
        rc, out = self.run_data('auto')
        self.assertEqual(rc, 0, out)

        def man(rel):
            return json.loads((self.root / rel / '_DATA.json').read_text(encoding='utf-8'))
        self.assertIn('PG_VERSION'.casefold(), man('pg/clusterA')['basis']['access'].casefold())
        self.assertEqual(man('pg/clusterA')['rule'], 'database')
        self.assertEqual(man('walarc')['rule'], 'database')
        self.assertEqual(man('vmstore')['rule'], 'vm-image')
        self.assertIn('按字节', man('vmstore')['basis']['access'])
        self.assertEqual(man('wt/feature')['rule'], 'git-checkout')
        self.assertEqual(man('runs/out-17')['rule'], 'produced-by-script')
        self.assertIn('make.ps1', man('runs/out-17')['basis']['access'])
        c = man('cold-stuff')
        self.assertTrue(c['basis_insufficient'] and c['tier'] == 'cold' and '天没写过' in c['basis']['tier'])
        m1 = man('mirror/m1/ds')
        self.assertFalse(m1['unique_copy'])
        self.assertIn('mirror/m2/ds', json.dumps(m1['copies']))

    def test_category_overrides(self):
        """access_overrides 按类别覆盖（别名也认）；要现行的决定；记 access_source；禁区不受影响；撤了恢复缺省。"""
        (self.root / 'pg' / 'main').mkdir(parents=True)
        (self.root / 'pg' / 'main' / 'PG_VERSION').write_text('16', encoding='utf-8')
        (self.root / 'pg' / 'main' / 'base.dat').write_bytes(b'd' * 300_000)
        (self.root / 'vmdisk').mkdir()
        (self.root / 'vmdisk' / 'a.vhdx').write_bytes(b'v' * 300_000)
        (self.root / 'locked' / 'db').mkdir(parents=True)
        (self.root / 'locked' / 'db' / 'PG_VERSION').write_text('16', encoding='utf-8')
        self.pj['guard']['deny_paths'] = [str(self.root / 'locked')]
        self.pj['modules']['data']['config'].update(roots=['.'], no_manifest_gb=0.0001)
        self.save()
        p = subprocess.run([sys.executable, '-X', 'utf8', str(self.root / 'knowledge' / 'tools' / 'kb.py'), 'decide', '--topic', 'data/open-db',
                            '--new-topic', '数据库目录', '--title', '本项目数据库和虚拟机目录可读', '--authority', 'user', '--quote', '这些可以读'],
                           capture_output=True, cwd=str(self.root), env=self.env)
        did = json.loads(p.stdout.decode('utf-8'))['id']
        self.pj['data'] = {'access_overrides': {'db': {'access': 'open', 'decision': did}, 'vm': {'access': 'open'}}}
        self.save()
        rc, out = self.run_data('auto')
        db = json.loads((self.root / 'pg' / 'main' / '_DATA.json').read_text(encoding='utf-8'))
        vm = json.loads((self.root / 'vmdisk' / '_DATA.json').read_text(encoding='utf-8'))
        self.assertEqual((db['rule'], db['access'], db['access_source']), ('database', 'open', f'override:{did}'))
        self.assertEqual((vm['access'], vm['access_source']), ('metadata_only', 'rule:vm-image'))   # 没写决定 id：不生效
        self.assertIn('access_overrides.vm', out)
        self.assertFalse((self.root / 'locked' / 'db' / '_DATA.json').exists())
        self.pj.pop('data')
        self.save()
        self.run_data('auto')
        db = json.loads((self.root / 'pg' / 'main' / '_DATA.json').read_text(encoding='utf-8'))
        self.assertEqual((db['access'], db['access_source']), ('metadata_only', 'rule:database'))

    def test_protected_child_not_inherit_parent_delete_rule(self):
        """父目录 keep_last 不把唯一副本、永久保留的子目录算进去；报 rule_conflict；子目录永远不进删除候选；父目录的删前清单不列它。"""
        self.new('drop', '--purpose', '发布包', '--tier', 'cold', '--access', 'open', '--regenerable', 'costly', '--not-unique',
                 '--retention', 'keep_last', '--keep', '2')
        for i in range(1, 5):
            d = self.root / 'drop' / f'v{i}'
            d.mkdir()
            (d / 'a.apk').write_bytes(b'a' * 1000)
            t = time.time() - (50 - i) * 86400
            os.utime(d, (t, t))
        (self.root / 'drop' / 'registered').mkdir()
        (self.root / 'drop' / 'registered' / 'signed.apk').write_bytes(b's' * 1000)
        self.new('drop/registered', '--purpose', '唯一的签名包', '--tier', 'cold', '--access', 'open', '--regenerable', 'no', '--unique-copy',
                 '--retention', 'forever')
        t = time.time() - 400 * 86400
        os.utime(self.root / 'drop' / 'registered', (t, t))
        items = self.report()
        drop = next(x for x in items.values() if x['path'].endswith('/drop'))
        reg = next(x for x in items.values() if x['path'].endswith('/drop/registered'))
        self.assertEqual(sorted(drop['info']['rotate_out']), ['v1', 'v2'])
        self.assertIn('rule_conflict', drop['codes'])
        self.assertIn('rule_conflict', reg['codes'])
        self.assertEqual(reg['level'], 0)
        rc, out = self.run_data('candidates')
        rows = next((self.root / 'ops' / 'data').glob('candidates_*.tsv')).read_text(encoding='utf-8').splitlines()[1:]
        self.assertFalse([r for r in rows if r.split('\t')[0].endswith('registered')])
        self.assertTrue([r for r in rows if r.split('\t')[0].endswith('/drop') and r.split('\t')[-1] == 'review'])
        rc, out = self.run_data('delete-plan', drop['id'])
        self.assertEqual(rc, 0, out)
        lst = next((self.root / 'ops' / 'data' / 'delete').glob('*.files.txt')).read_text(encoding='utf-8')
        self.assertNotIn('signed.apk', lst)                                # 有自己清单的子目录不进父目录的删前清单
        self.assertIn('v2、v1', out)                                        # 按子目录轮换的：只删轮换出去的那几个

    def test_delete_flow_typed_confirmation(self):
        """打字确认后智能体执行；没确认的不删；转述没带时间拒绝；路径或大小变了拒绝；凭据和唯一副本不出删除清单。"""
        ids = {}
        for n in ('old-a', 'old-b', 'old-c'):
            self.new(f'scratch/{n}', '--purpose', '临时结果', '--tier', 'scratch', '--access', 'open', '--regenerable', 'yes', '--not-unique')
            d = self.root / 'scratch' / n
            (d / 'sub').mkdir()
            for f in ('r.bin', 'sub/s.bin'):
                (d / f).write_bytes(b'0' * 2048)
                t = time.time() - 30 * 86400
                os.utime(d / f, (t, t))
            ids[n] = json.loads((d / '_DATA.json').read_text(encoding='utf-8'))['id']
        self.report()
        rc, out = self.run_data('delete-run', ids['old-a'])
        self.assertNotEqual(rc, 0)
        self.assertIn('没有用户打字确认', out)                              # 没确认：不删
        rc, out = self.run_data('delete-batch', ids['old-a'], ids['old-b'])
        self.assertEqual(rc, 0, out)
        bid = re.search(r'DEL-\d{8}-\d{6}', out).group(0)
        rc, out = self.run_data('confirm-delete', bid, '--quote', '好的，删吧')
        self.assertIn('一一对应', out)                                      # 原话没点到批次也没点到项：不记
        rc, out = self.run_data('confirm-delete', bid, '--quote', f'{bid} 这两个确认删除', '--relayed-by', '总协调')
        self.assertIn('--said-at', out)                                    # 转述没带时间：不记
        rc, out = self.run_data('confirm-delete', bid, '--quote', f'{bid} 这两个确认删除')
        self.assertEqual(rc, 0, out)
        (self.root / 'scratch' / 'old-b' / 'r.bin').write_bytes(b'1' * 9999)                 # 确认以后 old-b 变了
        rc, out = self.run_data('delete-run', ids['old-b'])
        self.assertNotEqual(rc, 0)
        self.assertIn('和确认时不一致', out)
        self.assertTrue((self.root / 'scratch' / 'old-b' / 'r.bin').is_file())
        rc, out = self.run_data('delete-run', ids['old-a'])
        self.assertEqual(rc, 0, out)
        self.assertFalse((self.root / 'scratch' / 'old-a').exists())       # 逐个文件删完，空目录一个一个去掉
        res = json.loads((self.root / 'ops' / 'data' / 'delete' / f'{ids["old-a"]}.result.json').read_text(encoding='utf-8'))
        self.assertEqual((res['removed'], res['left']), (3, []))
        self.assertTrue((self.root / 'scratch' / 'old-c' / 'r.bin').is_file())            # 没确认的项不删
        rc, out = self.run_data('delete-run', ids['old-a'])
        self.assertNotEqual(rc, 0)                                         # 同一次确认不能用两次
        self.new('data/keys', '--purpose', '密钥', '--tier', 'hot', '--access', 'open', '--regenerable', 'no', '--unique-copy')
        rc, out = self.run_data('delete-plan', json.loads((self.root / 'data' / 'keys' / '_DATA.json').read_text(encoding='utf-8'))['id'])
        self.assertNotEqual(rc, 0)                                         # 唯一副本、凭据、没过期的：不出删除清单

    @unittest.skipUnless(os.name == 'nt', '只读、隐藏属性是 Windows 的')
    def test_delete_readonly_hidden_and_locked(self):
        """只读、隐藏文件（像 git object）能删；删不掉的（被占用）按磁盘核对报出来、退出码非 0；清单外的只读文件不动。脚本路由由独立测试静态核验。"""
        def make(name):
            self.new(f'scratch/{name}', '--purpose', '临时检出', '--tier', 'scratch', '--access', 'open', '--regenerable', 'yes', '--not-unique')
            d = self.root / 'scratch' / name
            fs = []
            for i in range(3):
                f = d / '.git' / 'objects' / f'{i:02x}' / ('b' * 38)
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_bytes(b'o' * 300)
                fs.append(f)
            (d / 'work.txt').write_bytes(b'w' * 100)                     # 扫描不进 .git：再放一个普通的旧文件，让它过期
            fs.append(d / 'work.txt')
            t = time.time() - 30 * 86400
            for f in fs:
                os.utime(f, (t, t))
                subprocess.run(['attrib', '+R', '+H', str(f)], capture_output=True, check=True)
            return d, fs
        d1, f1 = make('run')
        d2, f2 = make('script')
        out_f = self.root / 'keep.txt'
        out_f.write_text('x', encoding='utf-8')
        subprocess.run(['attrib', '+R', str(out_f)], capture_output=True, check=True)
        self.report()
        ids = [json.loads((d / '_DATA.json').read_text(encoding='utf-8'))['id'] for d in (d1, d2)]
        rc, out = self.run_data('delete-batch', *ids)
        bid = re.search(r'DEL-\d{8}-\d{6}', out).group(0)
        self.run_data('confirm-delete', bid, '--quote', f'{bid} 确认删除')
        held = open(f1[0], 'rb')                                         # 占着一个：删不掉
        try:
            rc, out = self.run_data('delete-run', ids[0])
        finally:
            held.close()
        self.assertNotEqual(rc, 0, out)
        self.assertIn('未删成功 1 个', out)
        self.assertTrue(f1[0].exists() and not f1[1].exists() and not f1[2].exists())
        # 未锁定的另一项也走受控入口，遵守本机脚本执行策略。
        rc, out = self.run_data('delete-run', ids[1])
        self.assertEqual(rc, 0, out)
        self.assertFalse(any(f.exists() for f in f2))
        self.assertTrue(out_f.exists() and not (os.stat(out_f).st_mode & stat.S_IWRITE))   # 清单外的只读文件不动
        subprocess.run(['attrib', '-R', str(out_f)], capture_output=True)

    def test_deep_protected_blocks_rotation_of_its_ancestor_item(self):
        """唯一副本在两层以下（drop/coc-apk/x/registered）：父级 keep_last 不把 coc-apk 列成候选，也不算份数；报 rule_conflict 写明谁挡住的。"""
        self.new('drop', '--purpose', '发布包', '--tier', 'cold', '--access', 'open', '--regenerable', 'costly', '--not-unique',
                 '--retention', 'keep_last', '--keep', '2')
        names = ['coc-apk', 'v1', 'v2', 'v3', 'v4']
        for i, n in enumerate(names):
            (self.root / 'drop' / n).mkdir()
            (self.root / 'drop' / n / 'a.apk').write_bytes(b'a' * 1000)
        deep = self.root / 'drop' / 'coc-apk' / 'signed' / 'registered'
        deep.mkdir(parents=True)
        (deep / 's.apk').write_bytes(b's' * 1000)
        self.new('drop/coc-apk/signed/registered', '--purpose', '唯一的签名包', '--tier', 'cold', '--access', 'open', '--regenerable', 'no',
                 '--unique-copy', '--retention', 'forever')
        for i, n in enumerate(names):                                     # coc-apk 最老：没挡住的话它第一个被轮换出去
            t = time.time() - (100 - i) * 86400
            os.utime(self.root / 'drop' / n, (t, t))
        items = self.report()
        drop = next(x for x in items.values() if x['path'].endswith('/drop'))
        self.assertNotIn('coc-apk', drop['info'].get('rotate_out', []))
        self.assertEqual(sorted(drop['info']['rotate_out']), ['v1', 'v2'])   # 4 个普通版本留 2 个：coc-apk 不算份数
        self.assertIn('rule_conflict', drop['codes'])
        self.assertIn('coc-apk', drop['info']['rotate_blocked'])
        self.assertIn('registered', drop['info']['rotate_blocked'])
        self.assertEqual(drop['codes'].count('rule_conflict'), 1)
        rc, out = self.run_data('candidates')
        tsv = next((self.root / 'ops' / 'data').glob('candidates_*.tsv')).read_text(encoding='utf-8')
        self.assertNotIn('"coc-apk"', tsv)
        reg = next(x for x in items.values() if x['path'].endswith('/registered'))
        self.assertIn('rule_conflict', reg['codes'])
        self.assertTrue(reg['info'].get('never_candidate'))


if __name__ == '__main__':
    unittest.main()
