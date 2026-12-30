"""Synthetic no-Git regression checks for sync and read-only target validation."""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import scaffold
import smoke
import sync_instance as sync


def capture(root):
    return {p.relative_to(root): p.read_bytes() if p.is_file() else None for p in root.rglob('*')}


class SafetyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=smoke.temporary_parent())
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)
        self.root = self.path / 'demo'

    def invoke(self, root, *flags):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            status = sync.main(['--root', str(root), *flags])
        self.assertNotIn('--root TARGET --write', out.getvalue())
        return status

    def test_project_is_read_only(self):
        scaffold.scaffold('试用', self.root, git=False, group='basic')
        initial = capture(self.root)
        self.assertEqual(self.invoke(self.root), 0)
        self.assertEqual(self.invoke(self.root, '--write'), 2)
        with patch.object(smoke, 'run', side_effect=AssertionError('target code executed')):
            sync.check_project(self.root)
        self.assertEqual(capture(self.root), initial)
        events = json.loads((self.root / '.synapse/host.json').read_text('utf8'))['events']
        self.assertIn('kb.inject', [x['id'] for x in events['user.prompt']])
        self.assertIn('kb.entry-check', [x['id'] for x in events['tool.after']])
        self.assertIn('_order_kit', (self.root / 'ops/module.py').read_text('utf8'))

    def test_mismatch_or_missing_event_never_repaired(self):
        scaffold.scaffold('试用', self.root, git=False, group='basic')
        for rel, old, new in [('project.json', 'template_root', 'missing_binding'),
                              ('.synapse/host.json', 'kb.inject', 'bad-binding'),
                              ('ops/module.py', '_order_kit', 'unmanaged'),
                              ('licenses/synapse/LICENSE', '', 'foreign')]:
            with self.subTest(rel=rel):
                path = self.root / rel
                before = path.read_bytes()
                path.write_bytes(before.replace(old.encode(), new.encode(), 1) if old != '_order_kit'
                                 else before.replace(old.encode(), new.encode()))
                changed = capture(self.root)
                self.assertEqual(self.invoke(self.root), 2)
                self.assertEqual(self.invoke(self.root, '--write'), 2)
                self.assertEqual(capture(self.root), changed)
                path.write_bytes(before)

    def test_minimal_project_and_bad_host(self):
        scaffold.scaffold('最小项目', self.root, git=False, group='none')
        self.assertEqual(self.invoke(self.root), 0)
        (self.root / '.other-host').mkdir()
        changed = capture(self.root)
        self.assertEqual(self.invoke(self.root), 2)
        self.assertEqual(self.invoke(self.root, '--write'), 2)
        self.assertEqual(capture(self.root), changed)

    def test_library_restores_missing_copy_only(self):
        for rel in [*scaffold.rights_bundle(), 'tools/scaffold.py', 'template/.synapse/host.json',
                    'template/.synapse/hooks/guard.py', 'project.json', 'engineering-kit/0.4.5/bridge.py']:
            dest = self.root / rel
            dest.parent.mkdir(exist_ok=True, parents=True)
            dest.write_bytes((sync.BASE / rel).read_bytes())
        dest = self.root / 'user-level/guard.py'
        dest.parent.mkdir()
        self.assertEqual(self.invoke(self.root), 1)
        self.assertFalse(dest.exists())
        self.assertEqual(self.invoke(self.root, '--write'), 0)
        self.assertEqual(dest.read_bytes(), (self.root / 'template/.synapse/hooks/guard.py').read_bytes())
        dest.write_text('project-owned', encoding='utf8')
        self.assertEqual(self.invoke(self.root), 1)
        self.assertEqual(self.invoke(self.root, '--write'), 2)
        self.assertEqual(dest.read_bytes(), b'project-owned')


if __name__ == '__main__':
    unittest.main()
