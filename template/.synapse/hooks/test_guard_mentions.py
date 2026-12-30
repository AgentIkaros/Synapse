"""guard.py：“提到”一个禁区路径不算访问它；真的去读、去搜、去改才拦。

背景：派活的任务书里必须写明禁区是哪几个目录。任务书是通过发消息、开会话、写文件这些工具送出去的，
这些工具的消息和正文参数里出现禁区路径是正常的，不能拦。
路径全用虚构盘符 Q:，只做字符串比对，不访问文件系统。
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import guard  # noqa: E402

GUARD = os.path.join(HERE, 'guard.py')
DENY = 'Q:\\示例\\persona\\总控\\私密'
BRIDGE = 'Q:\\示例\\persona\\**\\_bridge\\**'
OTHER = 'Q:\\别的项目'
BRIEF = ('目标：整理服务器日志。\n隐私禁令（硬性）：Q:\\示例\\persona\\总控\\私密\\ 以及 Q:\\示例\\persona\\_bridge\\ 一律不读、不列、不搜、不复制、不改。\n'
         '产出：写到 Q:\\别的项目\\out.md。')
ONE_LINE = '禁区是 Q:\\示例\\persona\\总控\\私密 ，不要碰'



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

class Mentions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.cfg_path = os.path.join(cls.tmp.name, 'g.json')
        with open(cls.cfg_path, 'w', encoding='utf-8') as f:
            json.dump({'deny_paths': [DENY], 'deny_globs': [BRIDGE], 'ancestor_search': 'exclude'}, f, ensure_ascii=False)
        cls.cfg = guard.load_config(cls.cfg_path)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def ev(self, tool, cwd=OTHER, **ti):
        return guard.evaluate({'tool_name': tool, 'tool_input': ti, 'cwd': cwd}, self.cfg)

    def allowed(self, tool, **ti):
        self.assertIsNone(self.ev(tool, **ti), f'应放行：{tool} {list(ti)}')

    def denied(self, tool, **ti):
        r = self.ev(tool, **ti)
        self.assertIsInstance(r, str, f'应拒绝：{tool} {ti}')
        self.assertIn('是禁区', r)

    # ---- 提到：放行
    def test_messages_between_sessions(self):
        self.allowed('SendMessage', to='server-line', summary='派活：整理日志', message=BRIEF)
        self.allowed('SendMessage', to='server-line', message=ONE_LINE)
        self.allowed('SendMessage', to='x', message=DENY)                         # 消息正文哪怕只有这一条路径，也只是提到
        self.allowed('host.message.send', session_id='local_1', message=BRIEF)

    def test_starting_sessions_and_agents(self):
        self.assertIsNone(guard.evaluate({'tool_name': 'host.session.start', 'cwd': OTHER,
                                          'tool_input': {'title': '服务器线', 'prompt': BRIEF, 'cwd': OTHER, 'initiation': 'user_asked'}}, self.cfg))
        self.allowed('host.session.hand_off_to_session', title='接着做', remaining_plan=BRIEF)
        self.allowed('Agent', description='整理日志', prompt=BRIEF, subagent_type='general-purpose')
        self.allowed('Workflow', script='agent(' + json.dumps(BRIEF, ensure_ascii=False) + ')')

    def test_writing_text_that_mentions(self):
        self.allowed('Write', file_path=OTHER + '\\TASK.md', content=BRIEF)
        self.allowed('Edit', file_path=OTHER + '\\AGENTS.md', old_string='旧', new_string=ONE_LINE)
        self.allowed('NotebookEdit', notebook_path=OTHER + '\\a.ipynb', new_source=BRIEF)

    def test_other_prose_parameters(self):
        self.allowed('AskUserQuestion', questions=[{'question': ONE_LINE, 'header': '确认', 'options': [{'label': '好', 'description': ONE_LINE}]}])
        self.allowed('mcp__ccd_turn__wrap_up', recap=ONE_LINE)
        self.allowed('mcp__ccd_turn__update_plan', items=[{'content': ONE_LINE, 'status': 'pending'}])
        self.allowed('mcp__notes__add', text=BRIEF, tags=['隐私'])
        self.allowed('mcp__x__tool', extra='see Q:/示例/persona/总控/私密/k.txt please')      # 未知参数里的一句话
        self.allowed('Grep', path=OTHER, pattern='persona\\\\总控\\\\私密')                      # 匹配条件不是路径

    # ---- 访问：照旧拦
    def test_file_tools_pointing_into_the_zone(self):
        self.denied('Read', file_path=DENY + '\\a.txt')
        self.denied('Write', file_path=DENY + '\\a.txt', content='x')
        self.denied('Edit', file_path='Q:/示例/persona/总控/私密/a.txt', old_string='a', new_string='b')
        self.denied('NotebookEdit', notebook_path=DENY + '\\a.ipynb', new_source='x')
        self.denied('Grep', pattern='x', path=DENY)
        self.denied('Glob', pattern='*.txt', path='Q:\\示例\\persona\\a\\_bridge')
        self.denied('Glob', pattern='Q:/示例/persona/总控/私密/*.txt')

    def test_commands_that_really_read(self):
        for cmd in ('cat /q/示例/persona/总控/私密/a.txt', 'type Q:\\示例\\persona\\总控\\私密\\a.txt', 'cd /q/示例/persona/总控 && cat 私密/a.txt',
                    'python -c "print(open(\'Q:/示例/persona/总控/私密/k\').read())"', 'cp -r /q/示例/persona/总控/私密 /q/别的项目/x'):
            self.denied('Bash', command=cmd)
        self.denied('PowerShell', command='Get-Content Q:\\示例\\persona\\总控\\私密\\a.txt')

    def test_path_like_parameters_of_other_tools(self):
        self.denied('mcp__fs__read_file', path=DENY + '\\a.txt')
        self.denied('mcp__fs__read_many', paths=[OTHER + '\\a.txt', DENY + '\\b.txt'])
        self.denied('mcp__fs__copy', source=DENY + '\\a.txt', destination=OTHER + '\\a.txt')
        self.denied('mcp__x__run', options={'working_directory': 'Q:/示例/persona/总控/私密'})
        r = guard.evaluate({'tool_name': 'host.session.start', 'cwd': OTHER,
                            'tool_input': {'title': 'x', 'prompt': '做事', 'cwd': DENY}}, self.cfg)             # 把会话开在禁区里
        self.assertIsInstance(r, str)
        self.denied('SendUserFile', files=[DENY + '\\a.txt'], status='normal')
        self.denied('mcp__x__open', target='Q:/示例/persona/总控/私密/k.txt')
        self.denied('mcp__x__thing', whatever=DENY + '\\k.txt')                                  # 参数名不认识，但整个值就是一条路径
        self.denied('mcp__x__thing', input_file='见 Q:/示例/persona/总控/私密/k.txt')            # 参数名像路径，里面夹带的也查

    def test_message_tool_with_a_path_parameter_still_checked(self):
        # 同一个工具里：消息正文提到放行，路径类参数指进去照拦
        self.denied('mcp__chat__send', message=ONE_LINE, attachment_path=DENY + '\\a.txt')
        self.allowed('mcp__chat__send', message=ONE_LINE, attachment_path=OTHER + '\\a.txt')

    def test_commands_mentioning_in_prose_are_still_blocked(self):
        # 命令串分不清“提到”和“访问”，仍然拦；要带这样的文字就写进文件再传文件路径
        self.denied('Bash', command='echo "禁区是 Q:/示例/persona/总控/私密"')
        self.allowed('Bash', command='python notify.py --summary-file Q:/别的项目/summary.txt')

    def test_cli_message_passes_and_read_blocks(self):
        def run(event):
            p = subprocess.run([sys.executable, '-I', '-B', GUARD, '--config', self.cfg_path],
                               input=json.dumps(_host_event(event), ensure_ascii=False).encode('utf-8'), capture_output=True, timeout=20)
            return json.loads(p.stdout.decode('utf-8'))
        allowed = run({'tool_name': 'SendMessage', 'tool_input': {'to': 'x', 'message': BRIEF}, 'cwd': OTHER})
        self.assertEqual(allowed['schema'], 'synapse-host-decision/1')
        self.assertEqual(allowed['decision'], 'allow')
        denied = run({'tool_name': 'Read', 'tool_input': {'file_path': DENY + '\\a.txt'}, 'cwd': OTHER})
        self.assertEqual(denied['decision'], 'deny')


if __name__ == '__main__':
    unittest.main()
