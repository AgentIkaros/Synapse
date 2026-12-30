"""subagent_start.py：从 AGENTS.md 取“开工清单”一节，按 hook 的格式输出。"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import subagent_start  # noqa: E402

AGENTS = '''# 示例项目 · 智能体工作规则

## 硬规则

- 示例规则。

## 开工清单

接到一件事，动手之前照做。

1. **看到期待办**。
2. **查历史**：kb.py query。

## 怎么干活

1. 这一节不该被带出来。
'''


class SubagentStart(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_takes_only_the_checklist_section(self):
        (self.root / 'AGENTS.md').write_text(AGENTS, encoding='utf-8')
        body = subagent_start.checklist(self.root)
        self.assertTrue(body.startswith('接到一件事'))
        self.assertIn('查历史', body)
        self.assertNotIn('怎么干活', body)
        self.assertNotIn('示例规则', body)

    def test_context_names_the_rules_file(self):
        (self.root / 'AGENTS.md').write_text(AGENTS, encoding='utf-8')
        text = subagent_start.context(self.root)
        self.assertIn('AGENTS.md', text)
        self.assertIn('子智能体', text)
        self.assertIn('查历史', text)

    def test_checklist_as_last_section(self):
        (self.root / 'AGENTS.md').write_text('# x\n\n## 开工清单\n\n1. 查历史。\n', encoding='utf-8')
        self.assertEqual(subagent_start.checklist(self.root), '1. 查历史。')

    def test_no_file_or_no_section_gives_nothing(self):
        self.assertEqual(subagent_start.context(self.root), '')
        (self.root / 'AGENTS.md').write_text('# x\n\n## 硬规则\n\n- 无\n', encoding='utf-8')
        self.assertEqual(subagent_start.context(self.root), '')

    def test_cli_output_is_host_result(self):
        import shutil
        hooks = self.root / '.synapse' / 'hooks'
        hooks.mkdir(parents=True)
        script = hooks / 'subagent_start.py'
        script.write_bytes(Path(HERE, 'subagent_start.py').read_bytes())
        shutil.copyfile(Path(HERE).parent / 'host_protocol.py', self.root / '.synapse' / 'host_protocol.py')
        (self.root / 'AGENTS.md').write_text(AGENTS, encoding='utf-8')
        event = {'schema': 'synapse-host-event/1', 'event': 'agent.start', 'project_root': str(self.root),
                 'source': 'trusted-host', 'payload': {'agent_type': 'Explore', 'agent_id': 'a1'}}
        payload = json.dumps(event).encode('utf-8')
        p = subprocess.run([sys.executable, '-I', '-B', '-X', 'utf8', str(script)], input=payload, capture_output=True, timeout=20)
        self.assertEqual(p.returncode, 0)
        out = json.loads(p.stdout.decode('utf-8'))
        self.assertEqual(out['schema'], 'synapse-host-result/1')
        self.assertEqual(out['event'], 'agent.start')
        self.assertEqual(out['status'], 'ok')
        self.assertIn('查历史', out['context'])
        invalid = [b'{}', b'{', b' ' * 131073]
        for change in ({'source': 'untrusted'}, {'project_root': str(self.root.parent)},
                       {'event': 'session.start'}, {'payload': []}, {'tool': False},
                       {'payload': {'cwd': ''}}):
            invalid.append(json.dumps(dict(event, **change)).encode('utf-8'))
        for raw in invalid:
            with self.subTest(prefix=raw[:120]):
                p = subprocess.run([sys.executable, '-I', '-B', '-X', 'utf8', str(script)], input=raw, capture_output=True, timeout=20)
                self.assertEqual(p.returncode, 2)
                self.assertEqual(json.loads(p.stdout.decode('utf-8')), {
                    'schema': 'synapse-host-result/1', 'event': 'agent.start',
                    'status': 'invalid-event', 'context': ''})
        p = subprocess.run([sys.executable, '-I', '-B', '-X', 'utf8', str(script), '--print'], capture_output=True, timeout=20)
        self.assertEqual(p.returncode, 0)
        self.assertTrue(p.stdout.decode('utf-8').startswith('接到一件事'))
        (self.root / 'AGENTS.md').unlink()
        p = subprocess.run([sys.executable, '-I', '-B', '-X', 'utf8', str(script)], input=payload, capture_output=True, timeout=20)
        self.assertEqual(p.returncode, 0)
        self.assertEqual(json.loads(p.stdout.decode('utf-8'))['context'], '')
        p = subprocess.run([sys.executable, '-I', '-B', '-X', 'utf8', str(script)], input=b'{}', capture_output=True, timeout=20)
        self.assertEqual(p.returncode, 2)


if __name__ == '__main__':
    unittest.main()
