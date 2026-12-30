#!/usr/bin/env python3
"""collab 模块装卸时由 ops/module.py 调用：python -I setup.py install|config|uninstall。只用标准库。

install / config：协作区目录不存在就建好，放一份 README（已有的不覆盖）；建好本机私有目录；在 scan.code_exclude 里排除私有目录。
uninstall：什么都不删。协作区目录和私有目录都留着，告诉用户在哪。
"""
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = next((p for p in [HERE, *HERE.parents] if (p / 'project.json').is_file()), HERE.parents[2])


def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError):
            pass
    action = sys.argv[1] if len(sys.argv) > 1 else 'install'
    pj_path = ROOT / 'project.json'
    pj = json.loads(pj_path.read_text(encoding='utf-8-sig'))
    c = ((pj.get('modules') or {}).get('collab') or {}).get('config') or {}
    d = Path(str(c.get('dir') or 'collab'))
    d = d if d.is_absolute() else ROOT / d
    priv = Path(str(c.get('private_dir') or 'knowledge/_private'))
    priv = priv if priv.is_absolute() else ROOT / priv
    if action == 'uninstall':
        print(f'协作区 {d.as_posix()} 和本机私有目录 {priv.as_posix()} 都留着，没删；不要了自己逐个处理')
        return 0
    msgs = []
    if not d.exists():
        d.mkdir(parents=True)
        msgs.append(f'建了协作区目录 {d.as_posix()}')
    readme = d / 'README.md'
    if not readme.exists():
        readme.write_text((HERE.parent / 'collab-area' / 'README.md').read_text(encoding='utf-8'), encoding='utf-8')
    priv.mkdir(parents=True, exist_ok=True)
    ex = pj.setdefault('scan', {}).setdefault('code_exclude', [])
    try:
        rel = priv.resolve().relative_to(ROOT.resolve()).as_posix()
    except ValueError:
        rel = None
    if rel and rel not in ex:
        ex.append(rel)
        pj_path.write_text(json.dumps(pj, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')
    msgs.append(f'协作区：{d.as_posix()}；本机私有目录：{priv.as_posix()}')
    print('；'.join(msgs))
    return 0


if __name__ == '__main__':
    sys.exit(main())
