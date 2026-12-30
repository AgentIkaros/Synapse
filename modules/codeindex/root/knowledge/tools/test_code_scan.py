import contextlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import code_scan  # noqa: E402


def write(root, rel, text):
    p = Path(root) / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding='utf-8', newline='\n')
    return p


class CodeScanTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        write(self.root, 'project.json', json.dumps({
            'name': '示例网店',
            'guard': {'deny_paths': ['secret'], 'deny_globs': ['private*/**']},
            'scan': {'code_roots': ['.'], 'code_exclude': ['node_modules', 'knowledge/generated']},
        }))
        write(self.root, 'shop/__init__.py', '')
        write(self.root, 'shop/util.py', '"""订单工具函数。\n\n详细说明。"""\nMAX_ITEMS = 50\n\n'
              'def price_total(items):\n    return sum(items)\n\n\nclass Cart:\n    def add(self, x):\n        pass\n')
        write(self.root, 'shop/main.py', '# 示例网店入口\nimport os\nfrom . import util\nfrom .util import price_total\n'
              'import shop.util\n\n\ndef run():\n    return price_total([1])\n')
        write(self.root, 'web/app.js', "// 前端入口\nimport { fmt } from './lib';\nconst cfg = require('../web/conf.js');\n"
              "export function start() {}\nclass App {\n  render(x) {\n    return x;\n  }\n}\n"
              "const handler = async (e) => e;\nconst MAX_N = 5;\nimport 'react';\n")
        write(self.root, 'web/lib.js', 'export function fmt(s) { return s; }\n')
        write(self.root, 'web/conf.js', 'module.exports = {};\n')
        write(self.root, 'node_modules/dep/index.js', 'function inDep() {}\n')
        write(self.root, 'secret/hidden.py', 'def hidden(): pass\n')
        write(self.root, 'private_data/p.py', 'def private_fn(): pass\n')
        write(self.root, 'notes.md', '# 说明\n')
        write(self.root, 'tools/build.sh', '#!/bin/sh\n# 打包脚本\nsource ./env.sh\ndo_build() {\n  echo hi\n}\n')
        write(self.root, 'tools/env.sh', 'X=1\n')

    def tearDown(self):
        self.tmp.cleanup()

    def files(self):
        return code_scan.scan(self.root)['files']

    def test_python_symbols_and_deps(self):
        f = self.files()
        util = f['shop/util.py']
        self.assertEqual(util['summary'], '订单工具函数。')
        kinds = {(s['name'], s['kind']) for s in util['symbols']}
        self.assertTrue({('MAX_ITEMS', 'const'), ('price_total', 'func'), ('Cart', 'class'), ('Cart.add', 'method')} <= kinds)
        main = f['shop/main.py']
        self.assertEqual(main['summary'], '示例网店入口')
        self.assertIn('os', main['imports'])
        self.assertIn('shop/util.py', main['deps'])
        self.assertNotIn('os', ' '.join(main['deps']))
        self.assertEqual(len(util['sha1']), 40)

    def test_js_symbols_and_deps(self):
        app = self.files()['web/app.js']
        names = {(s['name'], s['kind']) for s in app['symbols']}
        self.assertTrue({('start', 'func'), ('App', 'class'), ('render', 'method'), ('handler', 'func'), ('MAX_N', 'const')} <= names)
        self.assertEqual(app['summary'], '前端入口')
        self.assertIn('react', app['imports'])
        self.assertEqual(sorted(app['deps']), ['web/conf.js', 'web/lib.js'])

    def test_shell_deps(self):
        sh = self.files()['tools/build.sh']
        self.assertEqual(sh['summary'], '打包脚本')
        self.assertIn('do_build', [s['name'] for s in sh['symbols']])
        self.assertEqual(sh['deps'], ['tools/env.sh'])

    def test_exclude_and_guard_not_entered(self):
        idx = code_scan.scan(self.root)
        keys = set(idx['files'])
        self.assertFalse(any(k.startswith(('node_modules', 'secret', 'private_data')) for k in keys))
        self.assertNotIn('notes.md', keys)
        self.assertEqual(idx['stats']['parsed'], len(keys))
        self.assertGreater(idx['stats']['files'], idx['stats']['parsed'])   # notes.md 计数不解析
        # 禁区目录不可读也不影响：说明根本没进
        text = json.dumps(idx, ensure_ascii=False)
        self.assertNotIn('hidden', text)
        self.assertNotIn('private_fn', text)

    def test_incremental(self):
        first = code_scan.scan(self.root)
        self.assertEqual(first['stats']['rescanned'], first['stats']['parsed'])
        second = code_scan.scan(self.root)
        self.assertEqual(second['stats']['rescanned'], 0)
        self.assertEqual(second['files'], first['files'])
        time.sleep(0.05)
        write(self.root, 'web/lib.js', 'export function fmt(s) { return s; }\nexport function fmt2() {}\n')
        third = code_scan.scan(self.root)
        self.assertEqual(third['stats']['rescanned'], 1)
        self.assertIn('fmt2', [s['name'] for s in third['files']['web/lib.js']['symbols']])
        os.remove(self.root / 'web/conf.js')
        fourth = code_scan.scan(self.root)
        self.assertEqual(fourth['stats']['removed'], 1)
        self.assertNotIn('web/conf.js', fourth['files'])
        self.assertEqual(fourth['files']['web/app.js']['deps'], ['web/lib.js'])
        idx = json.loads((self.root / 'knowledge/generated/code-index.json').read_text(encoding='utf-8'))
        self.assertEqual(idx['schema_version'], 1)
        self.assertEqual(set(idx['stats']), {'files', 'parsed', 'symbols', 'rescanned', 'removed', 'seconds'})
        self.assertFalse((self.root / 'knowledge/generated/code-index.json.tmp').exists())

    def test_big_file_skipped(self):
        write(self.root, 'big.py', '# x\n' + 'a = 1\n' * 200000)
        idx = code_scan.scan(self.root)
        self.assertNotIn('big.py', idx['files'])
        self.assertTrue(any('big.py' in d for d in idx['diagnostics']))

    def test_syntax_error_falls_back(self):
        write(self.root, 'bad.py', 'def ok():\n    pass\ndef broken(:\n')
        idx = code_scan.scan(self.root)
        self.assertIn('ok', [s['name'] for s in idx['files']['bad.py']['symbols']])
        self.assertTrue(any('bad.py' in d for d in idx['diagnostics']))

    def test_map_budget_and_priority(self):
        for i in range(60):
            write(self.root, f'gen/m{i:02d}.py', f'"""模块 {i} 的说明文字比较长一些用来撑预算。"""\ndef f{i}(): pass\n')
        idx = code_scan.scan(self.root)
        for budget in (300, 800, 4000):
            text = code_scan.repo_map(idx, budget)
            self.assertLessEqual(len(text), budget)
        small = code_scan.repo_map(idx, 300)
        self.assertIn('util.py', small)       # 被依赖的文件优先
        only = code_scan.repo_map(idx, 4000, 'web')
        self.assertIn('app.js', only)
        self.assertNotIn('util.py', only)

    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = code_scan.main(['--root', str(self.root), *args])
        return rc, out.getvalue(), err.getvalue()

    def test_cli(self):
        rc, _, err = self.run_cli('--query', 'cart')
        self.assertEqual(rc, 1)
        self.assertIn('先运行', err)
        rc, out, _ = self.run_cli()
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(out)['rescanned'], json.loads(out)['parsed'])
        rc, out, _ = self.run_cli('--query', 'cart')
        self.assertIn('shop/util.py:', out)
        self.assertIn('class Cart', out)
        rc, out, _ = self.run_cli('--query', 'util', '--limit', '3')
        self.assertLessEqual(len(out.strip().splitlines()), 3)
        self.assertIn('订单工具函数', out)
        rc, out, _ = self.run_cli('--file', 'shop/util.py')
        self.assertIn('被依赖：shop/main.py', out)
        rc, out, _ = self.run_cli('--map', '--budget-chars', '500')
        self.assertLessEqual(len(out.rstrip('\n')), 500)
        rc, _, err = self.run_cli('--file', 'nope.py')
        self.assertEqual(rc, 1)

    def test_norm_path(self):
        if os.name != 'nt':
            self.skipTest('Windows 路径')
        for s in (r'X:\a\b', 'X:/a/b', '/x/a/b', '//x/a/b'):
            self.assertEqual(str(code_scan.norm_path(s)).replace('\\', '/').lower(), 'x:/a/b')

    def test_throttle_stop_keeps_old(self):
        for i in range(450):
            write(self.root, f'many/f{i:03d}.py', f'def g{i}(): pass\n')
        full = code_scan.scan(self.root)
        os.remove(self.root / 'many/f449.py')
        calls = []
        part = code_scan.scan(self.root, throttle=lambda: calls.append(1) or True)
        self.assertEqual(len(calls), 1)
        self.assertEqual(part['stats']['removed'], 0)   # 没走到的不当删除
        self.assertEqual(len(part['files']), len(full['files']))


if __name__ == '__main__':
    unittest.main()
