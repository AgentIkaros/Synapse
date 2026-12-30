"""collab 模块自己的测试：setup.py 建协作区和私有目录、卸载不删东西；文件里只用装的时候能替换的占位。"""
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent


class CollabModuleTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / 'proj'
        dst = self.root / 'modules' / 'collab'
        (dst / 'tools').mkdir(parents=True)
        (dst / 'collab-area').mkdir()
        shutil.copy(HERE / 'tools' / 'setup.py', dst / 'tools' / 'setup.py')
        shutil.copy(HERE / 'collab-area' / 'README.md', dst / 'collab-area' / 'README.md')
        self.shared = Path(self.tmp.name) / 'team-folder' / 'proj'
        (self.root / 'project.json').write_text(json.dumps({'name': 'x', 'modules': {'collab': {'version': '1.0.0', 'config': {
            'dir': str(self.shared), 'private_dir': 'knowledge/_private', 'member': 'm1'}}}}), encoding='utf-8')
        self.setup_py = dst / 'tools' / 'setup.py'

    def tearDown(self):
        self.tmp.cleanup()

    def run_setup(self, action):
        p = subprocess.run([sys.executable, '-I', str(self.setup_py), action], capture_output=True, timeout=30)
        return p.returncode, p.stdout.decode('utf-8', 'replace')

    def test_install_creates_dirs_uninstall_keeps_them(self):
        rc, out = self.run_setup('install')
        self.assertEqual(rc, 0, out)
        self.assertTrue((self.shared / 'README.md').is_file())
        self.assertTrue((self.root / 'knowledge' / '_private').is_dir())
        pj = json.loads((self.root / 'project.json').read_text(encoding='utf-8'))
        self.assertIn('knowledge/_private', pj['scan']['code_exclude'])
        rc, out = self.run_setup('uninstall')
        self.assertEqual(rc, 0)
        self.assertTrue((self.shared / 'README.md').is_file())

    def test_only_fillable_placeholders(self):
        meta = json.loads((HERE / 'module.json').read_text(encoding='utf-8'))
        for rel in meta['files']:
            text = (HERE / rel).read_text(encoding='utf-8')
            self.assertEqual(set(re.findall(r'\{\{([A-Z_]+)\}\}', text)) - {'PYTHON', 'PROJECT_ROOT'}, set(), rel)
        self.assertTrue((HERE / 'README.md').is_file())


if __name__ == '__main__':
    unittest.main()
