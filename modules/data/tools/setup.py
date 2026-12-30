#!/usr/bin/env python3
"""data 模块装卸时由 ops/module.py 调用：python -I setup.py install|config|uninstall。只用标准库。

install / config：建报告目录。提醒 hook 写在 module.json 的 hooks 里，由 module.py 登记（装时加 --no-hooks 就不登记，
  以后用 ops/module.py hooks data on|off 开关）；这里不碰 .synapse/host.json。
uninstall：守卫里登记的 deny 目录**不撤**（撤了禁区就露出来了），要撤由用户自己改 project.json。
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
    pj = json.loads((ROOT / 'project.json').read_text(encoding='utf-8-sig'))
    if action != 'uninstall':
        c = ((pj.get('modules') or {}).get('data') or {}).get('config') or {}
        d = Path(str(c.get('reports_dir') or 'ops/data'))
        (d if d.is_absolute() else ROOT / d).mkdir(parents=True, exist_ok=True)
        print('报告目录已建')
    else:
        print('守卫里登记的 deny 目录留着没撤（撤了禁区就露出来了），要撤请用户自己改 project.json 的 guard')
    return 0


if __name__ == '__main__':
    sys.exit(main())
