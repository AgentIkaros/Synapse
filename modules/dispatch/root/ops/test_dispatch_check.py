"""dispatch_check.py 的测试：在临时项目里跑。"""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parent / 'dispatch_check.py'
BRIEF_A = '线名：line-a\n目标：改导出。\n写入集：src/report/、docs/a.md\n'
BRIEF_B = '线名：line-b\n目标：改报表。\n写入集：`src/report/export.py`\n'
BRIEF_C = '线名：line-c\n写入集：docs/b.md\n'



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

class DispatchCheckTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / 'ops').mkdir()
        shutil.copy(SRC, self.root / 'ops' / 'dispatch_check.py')
        candidates = [base / '.synapse' / 'host_protocol.py' for base in SRC.parents]
        candidates += [base / 'template' / '.synapse' / 'host_protocol.py' for base in SRC.parents]
        protocol = next(path for path in candidates if path.is_file())
        (self.root / '.synapse').mkdir()
        shutil.copyfile(protocol, self.root / '.synapse' / 'host_protocol.py')
        self.cfg({})

    def tearDown(self):
        self.tmp.cleanup()

    def cfg(self, extra):
        (self.root / 'project.json').write_text(json.dumps({'name': 'x', **extra}), encoding='utf-8')

    def run_cmd(self, *args, stdin=''):
        p = subprocess.run([sys.executable, '-I', str(self.root / 'ops' / 'dispatch_check.py'), *args], input=stdin.encode('utf-8'),
                           capture_output=True, timeout=30)
        return p.returncode, p.stdout.decode('utf-8'), p.stderr.decode('utf-8')

    def hook(self, prompt, tool='Agent'):
        value = {'tool_name': tool, 'tool_input': {'prompt': prompt}, 'cwd': str(self.root)}
        return self.run_cmd('hook', stdin=json.dumps(_host_event(value, project_root=self.root), ensure_ascii=False))

    def test_overlap_denied_after_auto_register(self):
        rc, out, _ = self.hook(BRIEF_A)
        self.assertTrue(_allowed_output(out), out)
        rc, out, _ = self.hook(BRIEF_B)
        self.assertIn('"deny"', out)
        self.assertIn('line-a', out)
        rc, out, _ = self.hook(BRIEF_C)
        self.assertNotIn('deny', out)
        self.run_cmd('close', '--line', 'line-a')
        rc, out, _ = self.hook(BRIEF_B)
        self.assertNotIn('deny', out)

    def test_cut_without_limit(self):
        rc, out, _ = self.hook('把第 3 章压缩一下')
        self.assertIn('[limit]', out)
        rc, out, _ = self.hook('把第 3 章压缩一下。上限：最多删 5 句，到上限就停')
        self.assertTrue(_allowed_output(out), out)

    def test_quote_ignored_personal_denied_collab(self):
        brief = '复述如下。用户原话：“就这么办”\n'
        rc, out, _ = self.hook(brief)
        self.assertTrue(_allowed_output(out), out)
        self.cfg({'collab': {'enabled': True}})
        rc, out, _ = self.hook(brief)
        self.assertIn('deny', out)

    def test_per_line_guard(self):
        self.cfg({'dispatch': {'lines': {'doc-*': {'allow': ['docs/'], 'deny': ['docs/final/'], 'measure': True}}}})
        rc, out, _ = self.hook('线名：doc-a\n写入集：src/x.py\n')
        self.assertIn('[guard]', out)
        self.assertIn('只许写', out)
        rc, out, _ = self.hook('线名：doc-a\n写入集：docs/final/a.md\n度量：现在 12 页，目标 10 页，编译后看页数\n')
        self.assertIn('不许写', out)
        rc, out, _ = self.hook('线名：doc-a\n写入集：docs/ch2.md\n')
        self.assertIn('度量', out)
        rc, out, _ = self.hook('线名：doc-b\n写入集：docs/ch2.md\n度量：现在 12 页，目标 10 页，编译后看页数\n')
        self.assertNotIn('deny', out)
        rc, out, _ = self.hook('线名：other\n写入集：src/x.py\n')
        self.assertNotIn('deny', out)

    def test_plain_prompt_untouched(self):
        rc, out, _ = self.hook('在 src 下找出所有读配置的地方')
        self.assertEqual((rc, out.strip()), (0, ''))

    def test_cli_register_and_list(self):
        f = self.root / 'brief.md'
        f.write_text(BRIEF_A, encoding='utf-8')
        rc, out, _ = self.run_cmd('register', '--line', 'line-a', str(f))
        self.assertEqual(rc, 0)
        rc, out, _ = self.run_cmd('list')
        self.assertIn('src/report', out)
        f.write_text(BRIEF_B, encoding='utf-8')
        rc, out, _ = self.run_cmd('check', str(f))
        self.assertEqual(rc, 1)


if __name__ == '__main__':
    unittest.main()
