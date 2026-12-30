"""ledger.py 的测试：用合成的会话记录，不读真实会话。"""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parent / 'ledger.py'


def user(text, ts='2026-11-21T01:00:00.000Z', **kw):
    return dict({'type': 'user', 'timestamp': ts, 'isSidechain': False,
                 'message': {'role': 'user', 'content': text}}, **kw)


def user_list(texts, **kw):
    return dict({'type': 'user', 'timestamp': '2026-11-21T01:05:00.000Z',
                 'message': {'role': 'user', 'content': [{'type': 'text', 'text': t} for t in texts]}}, **kw)


def tool_result():
    return {'type': 'user', 'toolUseResult': {'stdout': 'x'}, 'message': {'role': 'user', 'content': [
        {'type': 'tool_result', 'tool_use_id': 'a', 'content': '工具输出，不应进会话账'}]}}


def assistant(*uses):
    return {'type': 'assistant', 'message': {'role': 'assistant', 'content': [
        {'type': 'thinking', 'thinking': '想法'}, {'type': 'text', 'text': '助手的话，不进会话账'},
        *[{'type': 'tool_use', 'id': f'u{i}', 'name': n, 'input': inp} for i, (n, inp) in enumerate(uses)]]}}


class LedgerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / 'ops').mkdir()
        shutil.copy(SRC, self.root / 'ops' / 'ledger.py')
        self.set_ledger(True)
        self.tr = self.root / 'transcript.jsonl'
        self.sd = self.root / 'knowledge' / 'handover' / '_sessions'

    def tearDown(self):
        self.tmp.cleanup()

    def set_ledger(self, on):
        (self.root / 'project.json').write_text(json.dumps({'name': '示例网店', 'features': {'ledger': on}}),
                                                encoding='utf-8')

    def append(self, *rows, raw=None):
        with open(self.tr, 'a', encoding='utf-8', newline='\n') as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + '\n')
            if raw:
                f.write(raw)

    def run_cmd(self, *args, stdin=None):
        p = subprocess.run([sys.executable, '-I', str(self.root / 'ops' / 'ledger.py'), *args],
                           capture_output=True, timeout=30, input=stdin)
        return p.returncode, p.stdout.decode('utf-8'), p.stderr.decode('utf-8')

    def capture(self, sid='abcdef1234567890', *extra):
        rc, out, err = self.run_cmd('capture', '--transcript', str(self.tr), '--session', sid, *extra)
        self.assertEqual(rc, 0, err)
        return out

    def ledgers(self):
        return sorted(self.sd.glob('*.md')) if self.sd.exists() else []

    def meta(self, p):
        lines = p.read_text(encoding='utf-8').split('\n')
        self.assertEqual((lines[0], lines[2]), ('---', '---'))
        return json.loads(lines[1])

    def test_capture_content(self):
        long = '长' * 4100
        self.append(
            {'type': 'queue-operation', 'operation': 'x'},
            user('把示例网店的运费改成满 99 包邮。\n```\n代码块也要原样\n```'),
            user('<system-reminder>系统提醒</system-reminder>'),
            user('元消息', isMeta=True),
            user('<command-name>/model</command-name>'),
            user('<local-command-stdout>x</local-command-stdout>'),
            user('<task-notification>后台任务完成</task-notification>'),
            user('子智能体的提示词', isSidechain=True),
            tool_result(),
            user_list(['第二条，列表形式']),
            user('<cross-session-message from="商品线">上架做完了</cross-session-message>'),
            user(long),
            assistant(('Edit', {'file_path': 'src/a.py', 'old_string': 'a', 'new_string': 'b'}),
                      ('Write', {'file_path': 'src/b.py', 'content': 'x'}),
                      ('Edit', {'file_path': 'src/a.py', 'old_string': 'c', 'new_string': 'd'}),
                      ('NotebookEdit', {'notebook_path': 'nb/c.ipynb', 'new_source': 'x'}),
                      ('Bash', {'command': 'python knowledge/tools/kb.py decide --quote "满 99 包邮" ' + 'x' * 400}),
                      ('Bash', {'command': 'python ops/inbox.py send --task t --status DONE --summary s'}),
                      ('PowerShell', {'command': 'python knowledge\\tools\\kb.py withdraw D-1'}),
                      ('Bash', {'command': 'python knowledge/tools/kb.py query 运费'}),
                      ('Read', {'file_path': 'src/c.py'})),
        )
        out = self.capture()
        files = self.ledgers()
        self.assertEqual(len(files), 1)
        self.assertIn(str(files[0]), out)
        self.assertRegex(files[0].name, r'^\d{8}T\d{6}Z-abcdef12\.md$')
        m = self.meta(files[0])
        self.assertEqual(set(m), {'id', 'session', 'transcript', 'line_from', 'line_to', 'captured_at', 'trigger', 'status'})
        self.assertEqual((m['id'], m['line_from'], m['line_to'], m['trigger'], m['status']),
                         (files[0].stem, 1, 13, 'auto', 'open'))
        text = files[0].read_text(encoding='utf-8')
        body_user = text.split('## 用户原话')[1].split('## 其他会话转来')[0]
        self.assertIn('把示例网店的运费改成满 99 包邮。\n```\n代码块也要原样\n```', body_user)
        self.assertIn('````text', body_user)              # 原文含 ``` 时外层用更长的围栏
        self.assertIn('（第 2 行）', body_user)
        self.assertIn('2026-11-21T01:00:00.000Z', body_user)
        self.assertIn('第二条，列表形式', body_user)
        self.assertIn('（第 10 行）', body_user)
        self.assertIn('长' * 4000 + '\n…（原文 4100 字符，已截断到 4000）', body_user)
        self.assertNotIn('长' * 4001, body_user)
        for bad in ('系统提醒', '元消息', '/model', 'local-command', '后台任务完成', '子智能体的提示词',
                    '工具输出', '助手的话', 'cross-session'):
            self.assertNotIn(bad, body_user)
        body_cross = text.split('## 其他会话转来')[1].split('## 改过的文件')[0]
        self.assertIn('<cross-session-message from="商品线">上架做完了</cross-session-message>', body_cross)
        body_files = text.split('## 改过的文件')[1].split('## 记过的决定和通知')[0]
        self.assertEqual([ln for ln in body_files.splitlines() if ln.startswith('- ')],
                         ['- `src/a.py`', '- `src/b.py`', '- `nb/c.ipynb`'])
        body_cmd = text.split('## 记过的决定和通知')[1]
        decide = 'python knowledge/tools/kb.py decide --quote "满 99 包邮" ' + 'x' * 400
        self.assertIn('\n' + decide[:300] + '\n', body_cmd)
        self.assertNotIn('x' * 260, body_cmd)
        self.assertIn('inbox.py send', body_cmd)
        self.assertIn('kb.py withdraw D-1', body_cmd)
        self.assertNotIn('query', body_cmd)
        self.assertNotIn(b'\r\n', files[0].read_bytes())

    def test_incremental_and_no_user(self):
        self.append(user('第一段'))
        self.capture()
        self.assertEqual(len(self.ledgers()), 1)
        self.capture()                                   # 没有新行
        self.assertEqual(len(self.ledgers()), 1)
        self.append(assistant(('Edit', {'file_path': 'x.py'})), tool_result(),
                    user('<system-reminder>r</system-reminder>'))
        self.capture()                                   # 新行里没有用户消息：不生成、不推进
        self.assertEqual(len(self.ledgers()), 1)
        self.append(user('第二段'))
        self.capture('abcdef1234567890', '--trigger', 'manual')
        files = self.ledgers()
        self.assertEqual(len(files), 2)
        m = self.meta(files[-1])
        self.assertEqual((m['line_from'], m['line_to'], m['trigger']), (2, 5, 'manual'))
        text = files[-1].read_text(encoding='utf-8')
        self.assertIn('第二段', text)
        self.assertNotIn('第一段', text)
        self.assertIn('- `x.py`', text)
        state = json.loads((self.sd / '.state.json').read_text(encoding='utf-8'))
        self.assertEqual(state['abcdef1234567890']['line'], 5)

    def test_partial_last_line_and_bad_json(self):
        self.append(user('完整'), raw='{"type": "user", "message": {"content": "半行')
        self.capture()
        m = self.meta(self.ledgers()[0])
        self.assertEqual(m['line_to'], 1)
        with open(self.tr, 'a', encoding='utf-8', newline='\n') as f:
            f.write('"}}\n不是JSON\n')
        self.append(user('后来'))
        self.capture()
        files = self.ledgers()
        self.assertEqual(len(files), 2)
        text = files[-1].read_text(encoding='utf-8')
        self.assertIn('半行', text)
        self.assertIn('后来', text)

    def test_sessions_independent(self):
        self.append(user('甲会话'))
        self.capture('session-aaaaaaaa')
        self.capture('session-bbbbbbbb')
        self.assertEqual(len(self.ledgers()), 2)

    def test_feature_off(self):
        self.set_ledger(False)
        self.append(user('不该留底'))
        self.assertEqual(self.capture(), '')
        self.assertEqual(self.ledgers(), [])

    def test_hook_mode(self):
        self.append(user('经 hook 留底'))
        ev = json.dumps({'session_id': '12345678-aaaa', 'transcript_path': str(self.tr), 'hook_event_name': 'PreCompact',
                         'trigger': 'manual', 'cwd': str(self.root)}).encode('utf-8')
        rc, out, err = self.run_cmd('capture', '--hook', stdin=ev)
        self.assertEqual((rc, out), (0, ''), err)
        m = self.meta(self.ledgers()[0])
        self.assertEqual((m['session'], m['trigger']), ('12345678-aaaa', 'manual'))
        rc, out, err = self.run_cmd('capture', '--hook', stdin=b'{bad')
        self.assertEqual(rc, 0)
        self.assertIn('ledger.py', err)
        rc, _, err = self.run_cmd('capture', '--hook',
                                  stdin=json.dumps({'session_id': 's', 'transcript_path': 'nope.jsonl'}).encode())
        self.assertEqual(rc, 0)
        rc, _, err = self.run_cmd('capture', '--transcript', 'nope.jsonl', '--session', 's')
        self.assertEqual(rc, 1)
        self.assertIn('不存在', err)

    def compact(self, **overrides):
        # 可直接在模块源码树或 tools/run_tests.py 拼装的工程内运行。
        source = SRC.parents[1] / '.synapse'
        if SRC.parents[1].name == 'root' and SRC.parents[2].name == 'kb':
            source = SRC.parents[4] / 'template' / '.synapse'
        host = self.root / '.synapse'
        (host / 'hooks').mkdir(parents=True, exist_ok=True)
        script = host / 'hooks' / 'precompact.py'
        shutil.copyfile(source / 'host_protocol.py', host / 'host_protocol.py')
        shutil.copyfile(source / 'hooks' / script.name, script)
        payload = dict(session_id='neutral-1', transcript_path=str(self.tr), capture_authorized=True)
        payload.update(overrides)
        event = dict(schema='synapse-host-event/1', event='session.compact', source='trusted-host',
                     project_root=str(self.root), payload=payload)
        p = subprocess.run([sys.executable, '-I', '-B', '-X', 'utf8', str(script)], cwd=self.root,
                           input=json.dumps(event).encode('utf-8'), capture_output=True, timeout=30)
        result = json.loads(p.stdout.decode('utf-8'))
        self.assertEqual(p.stderr, b'')
        self.assertEqual(result, {'schema': 'synapse-host-result/1', 'event': 'session.compact',
                                  'status': result['status'], 'context': ''})
        return p.returncode, result['status']

    def test_compact_default_auto_manual(self):
        self.append(user('合成的压缩记录'))
        for number, trigger in enumerate((None, 'auto', 'manual')):
            with self.subTest(trigger=trigger):
                sid = f'compact{number}'
                opts = {'trigger': trigger} if trigger else {}
                self.assertEqual(self.compact(session_id=sid, **opts), (0, 'ok'))
                files = [p for p in self.ledgers() if self.meta(p)['session'] == sid]
                self.assertEqual(len(files), 1)
                self.assertEqual(self.meta(files[0])['trigger'], trigger or 'auto')
                self.assertIn('合成的压缩记录', files[0].read_text(encoding='utf-8'))
        self.assertEqual(self.compact(session_id=sid, **opts), (0, 'ok'))
        self.assertEqual(len(self.ledgers()), 3)  # 无新行无需写新账

    def test_compact_capture_errors_are_reported_without_content(self):
        denied = (2, 'invalid-event-or-action')
        self.assertEqual(self.compact(), denied)  # 文件尚不存在，ledger 退出 1
        self.append(user('不应在错误响应中出现'))
        self.assertEqual(self.compact(trigger='invalid'), denied)  # ledger 退出 2
        self.assertEqual(self.compact(session_id=''), denied)
        self.assertEqual(self.compact(transcript_path=str(self.root.parent / 'outside.jsonl')), denied)
        self.assertEqual(self.compact(capture_authorized=False), (0, 'ok'))
        (self.root / 'ops' / 'ledger.py').unlink()
        self.assertEqual(self.compact(), denied)
        self.assertEqual(self.ledgers(), [])

    def test_pending_and_done(self):
        rc, out, _ = self.run_cmd('pending', '--brief')
        self.assertEqual(out, '')
        self.append(user('一'))
        self.capture('s1')
        self.append(user('二'))
        self.capture('s1')
        files = self.ledgers()
        self.assertEqual(len(files), 2)
        rc, out, _ = self.run_cmd('pending', '--brief')
        self.assertEqual(out.strip(), f'未整理的会话账 2 份，最早 {files[0].name}')
        rc, out, err = self.run_cmd('done', files[0].stem, '--by', '总协调')
        self.assertEqual(rc, 0, err)
        m = self.meta(files[0])
        self.assertEqual((m['status'], m['done_by']), ('done', '总协调'))
        self.assertTrue(m['done_at'])
        self.assertIn('一', files[0].read_text(encoding='utf-8'))
        rc, out, _ = self.run_cmd('pending', '--brief')
        self.assertEqual(out.strip(), f'未整理的会话账 1 份，最早 {files[1].name}')
        self.assertEqual(len(json.loads(self.run_cmd('pending', '--json')[1])), 1)
        rc, _, err = self.run_cmd('done', 'nope', '--by', 'x')
        self.assertEqual(rc, 1)
        self.assertIn('没有这份会话账', err)
        rc, _, _ = self.run_cmd('done', '../x', '--by', 'x')
        self.assertEqual(rc, 1)


if __name__ == '__main__':
    unittest.main()
