"""release 模块的测试：发两版、导出宏、扫旧数。临时目录里跑。"""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent


class ReleaseTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / 'proj'
        tools = self.root / 'modules' / 'release' / 'tools'
        tools.mkdir(parents=True)
        shutil.copy(HERE / 'tools' / 'release.py', tools / 'release.py')
        self.tool = tools / 'release.py'
        (self.root / 'project.json').write_text(json.dumps({'name': 'x', 'modules': {'release': {'version': '1.0.0', 'config': {
            'releases_dir': 'releases', 'scan_globs': ['docs/*.tex'], 'scan_units': ['kg']}}}}), encoding='utf-8')
        (self.root / 'inputs.csv').write_text('a,1\n', encoding='utf-8')

    def tearDown(self):
        self.tmp.cleanup()

    def run_tool(self, *args):
        p = subprocess.run([sys.executable, '-I', str(self.tool), *args], capture_output=True, timeout=60, cwd=str(self.root))
        return p.returncode, p.stdout.decode('utf-8'), p.stderr.decode('utf-8')

    def values(self, name, data):
        f = self.root / name
        f.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
        return str(f)

    def test_two_releases_export_and_scan(self):
        v1 = self.values('v1.json', {'mass': {'value': 1200.0, 'unit': 'kg', 'fmt': '.1f', 'label': '总质量'}, 'span': 31.5})
        rc, out, err = self.run_tool('make', '--id', 'R01', '--values', v1, '--inputs', 'inputs.csv', '--note', '第一版')
        self.assertEqual(rc, 0, err)
        rc, _, err = self.run_tool('make', '--id', 'R01', '--values', v1)
        self.assertEqual(rc, 2)
        self.assertIn('已存在', err)
        csvf = self.root / 'v2.csv'
        csvf.write_text('key,value,unit,fmt,label\nmass,1234.5,kg,.1f,总质量\nspan,32,,,\n', encoding='utf-8')
        rc, out, err = self.run_tool('make', '--id', 'R02', '--values', str(csvf))
        self.assertEqual(rc, 0, err)
        self.assertEqual(self.run_tool('current')[1].strip(), 'R02')
        self.assertEqual(self.run_tool('get', 'mass')[1].strip(), '1234.5')
        retired = json.loads((self.root / 'releases' / 'R02' / 'retired.json').read_text(encoding='utf-8'))
        self.assertEqual(retired['mass'], [1200.0])
        man = json.loads((self.root / 'releases' / 'R01' / 'manifest.json').read_text(encoding='utf-8'))
        self.assertIn('inputs.csv', man['inputs'])
        rc, out, _ = self.run_tool('diff', 'R01', 'R02')
        self.assertIn('mass：1200.0 → 1234.5', out)
        rc, out, err = self.run_tool('export', '--format', 'tex', '--out', 'docs/values.tex')
        tex = (self.root / 'docs' / 'values.tex').read_text(encoding='utf-8')
        self.assertIn('\\csname relv@mass\\endcsname{1234.5\\,kg}', tex)
        self.assertIn('\\def\\ReleaseId{R02}', tex)
        (self.root / 'docs' / 'ch1.tex').write_text(
            '总质量为 1200.0 kg。\n'                      # 旧值
            '总质量 1300 kg 是另一种说法。\n'             # 和现行值不符
            '翼展 \\V{span}，见第 3 章 \\ref{sec:3}。\n'   # 用了宏，不报
            '质量 999 kg 是对照组。 numscan:ok\n'         # 放行
            '另一个部件 77 kg。\n', encoding='utf-8')     # strict：没有来源
        rc, out, _ = self.run_tool('scan', '--json')
        rows = json.loads(out)
        kinds = sorted((r['kind'], r['line']) for r in rows)
        self.assertEqual(kinds, [('mismatch', 2), ('old', 1)])
        rc, out, _ = self.run_tool('scan', '--strict', '--json')
        self.assertIn(('nosource', 5), [(r['kind'], r['line']) for r in json.loads(out)])
        self.assertEqual(rc, 1)

    def test_units_rounding_thousands_git_baseline_allow(self):
        v1 = self.values('a.json', {'mass': {'value': 1234.0, 'unit': 'kg'}, 'range': {'value': 40000, 'unit': 'm'}})
        self.run_tool('make', '--id', 'R01', '--values', v1)
        v2 = self.values('b.json', {'mass': {'value': 1250.47, 'unit': 'kg'}, 'range': {'value': 42000, 'unit': 'm'}})
        self.run_tool('make', '--id', 'R02', '--values', v2)
        doc = self.root / 'docs' / 'a.tex'
        doc.parent.mkdir(exist_ok=True)
        doc.write_text('现行：1.25~t，1250.5 kg，42 km，\\SI{42000}{m}。\n'       # 换算、按位数四舍五入：都对得上现行值
                       '旧的：1.234 t。\n'                                         # 旧值（换算后 1234 kg）
                       '射程 40,000 m 是旧的。\n'                                  # 40,000 不能拆出 000
                       '图宽 width=40 mm 不算。\n', encoding='utf-8')
        rc, out, _ = self.run_tool('scan', 'docs/a.tex', '--json')
        rows = json.loads(out)
        self.assertEqual(sorted((r['kind'], r['line'], r['text']) for r in rows), [('old', 2, '1.234 t'), ('old', 3, '40,000 m')])
        self.assertFalse(any('000' == r['text'].split()[0] for r in rows))
        # git：基线里原来就有的旧数只提示，这次新增的才拦
        g = lambda *a: subprocess.run(['git', '-C', str(self.root), *a], capture_output=True, check=True,
                                      env={**__import__('os').environ, 'GIT_AUTHOR_NAME': 't', 'GIT_AUTHOR_EMAIL': 't@example.invalid',
                                           'GIT_COMMITTER_NAME': 't', 'GIT_COMMITTER_EMAIL': 't@example.invalid'})
        if shutil.which('git'):
            g('init', '-q')
            g('add', 'docs/a.tex')
            g('commit', '-qm', 'base')
            doc.write_text(doc.read_text(encoding='utf-8') + '新加的旧数 1234 kg。\n', encoding='utf-8')
            g('commit', '-qam', 'new')
            rc, out, _ = self.run_tool('scan', 'docs/*.tex', '--repo', str(self.root), '--rev', 'HEAD', '--baseline', 'HEAD~1', '--json')
            rows = json.loads(out)
            self.assertEqual(rc, 1)
            self.assertEqual([r['text'] for r in rows if not r.get('known')], ['1234 kg'])
            g('checkout', '-q', 'HEAD~1')
            rc, out, _ = self.run_tool('scan', 'docs/*.tex', '--repo', str(self.root), '--rev', 'HEAD', '--baseline', 'HEAD', '--json')
            self.assertEqual(rc, 0)                       # 只有原来就有的：不拦
        rc, _, err = self.run_tool('scan', 'docs/a.tex', '--strict', '--draft-allow', 'releases/allow_draft.csv')
        draft = (self.root / 'releases' / 'allow_draft.csv').read_text(encoding='utf-8-sig')
        self.assertIn('docs/a.tex,1.234,t', draft)
        (self.root / 'releases' / 'allow.csv').write_text('file,value,unit,note\n,1.234,t,核过：这是对照组\ndocs/a.tex,"40,000",m,核过\n', encoding='utf-8')
        rc, out, _ = self.run_tool('scan', 'docs/a.tex', '--json')
        self.assertEqual(json.loads(out), [])

    def test_table_adapter_with_display_and_history(self):
        shutil.copy(HERE / 'tools' / 'table_to_values.py', self.tool.parent / 'table_to_values.py')
        (self.root / 'tab.csv').write_text('编号,量,定型值,单位,出处\nT-001,总质量,1250.40,kg,计算 R7\nT-002,翼展,31.5,m,\nT-003,备注,待定,,\n',
                                           encoding='utf-8')
        (self.root / 'old.csv').write_text('编号,量,定型值,单位\nT-001,总质量,1.2,t\nT-002,翼展,31.5,m\n', encoding='utf-8')
        (self.root / 'display.csv').write_text('key,unit,fmt\nT-001,t,.2f\n', encoding='utf-8')
        p = subprocess.run([sys.executable, '-I', str(self.tool.parent / 'table_to_values.py'), '--table', 'tab.csv', '--out', 'v.csv',
                            '--id-col', '编号', '--value-col', '定型值', '--unit-col', '单位', '--label-col', '量', '--source-col', '出处',
                            '--display', 'display.csv', '--previous', 'old.csv', '--history-out', 'hist.json'],
                           capture_output=True, timeout=60, cwd=str(self.root))
        out = p.stdout.decode('utf-8')
        self.assertEqual(p.returncode, 0, p.stderr.decode('utf-8'))
        self.assertIn('跳过不是数的 1 行', out)
        self.assertEqual(json.loads((self.root / 'hist.json').read_text(encoding='utf-8')), {'T-001': [1200.0]})
        rc, _, err = self.run_tool('make', '--id', 'R01', '--values', 'v.csv', '--retired-extra', 'hist.json')
        self.assertEqual(rc, 0, err)
        self.assertEqual(self.run_tool('get', 'T-001')[1].strip(), '1250.40')      # 按表里写的位数显示
        self.assertEqual(self.run_tool('get', 'T-001@t')[1].strip(), '1.25')
        (self.root / 'docs').mkdir(exist_ok=True)
        (self.root / 'docs' / 'r.tex').write_text('总质量约 1.2 t。\n', encoding='utf-8')
        rc, out, _ = self.run_tool('scan', '--json')
        self.assertEqual([r['kind'] for r in json.loads(out)], ['old'])           # 第一次发包也能查到旧表里的旧值

    def test_no_release_yet(self):
        rc, _, err = self.run_tool('get', 'x')
        self.assertEqual(rc, 2)
        self.assertIn('还没有发布包', err)


if __name__ == '__main__':
    unittest.main()
