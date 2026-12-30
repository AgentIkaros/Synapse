"""PostToolUse hook（Edit / Write 之后）：刚改的是知识库条目，就当场校验这一条，把问题直接回给模型。

有错误：退出码 2，stderr 给错误清单（模型会看到并去修）。只有警告：作为补充上下文给出，不算失败。
改的不是条目，或者脚本自己出错：什么都不做。
"""
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
ENTRIES = (ROOT / 'knowledge' / 'entries').resolve()



def read_host_event(expected, root):
    import importlib.util
    location = Path(root) / ".synapse" / "host_protocol.py"
    if not location.is_file():
        raise ValueError("neutral host protocol unavailable")
    spec = importlib.util.spec_from_file_location("synapse_host_protocol", location)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.read_event(expected, root)

def main():
    hook = read_host_event('tool.after',ROOT)
    raw = str(hook['tool_input'].get('file_path') or '')
    if not raw.lower().endswith('.md'):return 0
    path=Path(raw)
    if not path.is_absolute():path=Path(hook['cwd'])/path
    if not path.resolve().is_relative_to(ENTRIES):return 0
    done=subprocess.run([sys.executable,'-I','-B','-X','utf8',str(ROOT/'knowledge/tools/kb.py'),'validate','--only',path.stem],capture_output=True,timeout=25,cwd=ROOT)
    data=json.loads(done.stdout.decode('utf-8-sig'))
    errors,warnings=data.get('errors') or [],data.get('warnings') or []
    context='\n'.join(errors[:12]+warnings[:6])
    print(json.dumps({'schema':'synapse-host-result/1','event':'tool.after','status':'invalid' if errors else 'ok','context':context},ensure_ascii=False))
    return 2 if errors else 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception as exc:    # noqa: BLE001
        sys.stderr.write(f'entry_check hook: {exc}\n')
        sys.exit(0)
