"""把模板的全部测试跑一遍（维护模板时用）。

  python tools/run_tests.py [--python <python.exe>]

薄核心（template/）和各模块 root/ 下的工具、测试，按项目里的相对路径拼进一个临时目录（等于“全部模块都装上”的项目），
在那里逐个目录跑 test_*.py；tools/fixture_shop.py（知识库评测用的虚构数据）也放进去，测试照常 import。
另外跑 legacy/、user-level/agent-kit/、modules/<名字>/ 顶层的 test_*.py（它们自己找模板里的文件）。
还查：每个模块的 module.json 有一句话简介（不超过 30 字）、依赖的模块存在、模块组的成员存在；
template/、legacy/、tools/、user-level/agent-kit/、modules/ 里没有 __pycache__。
每个目录一行结果；有失败退出码 1。
"""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
BASE = Path(__file__).resolve().parents[1]
TEMPLATE = BASE / 'template'
MODULES = BASE / 'modules'
SUMMARY_MAX = 30


def check_module_meta(mods):
    """每个模块文件夹都要有 module.json，name 和文件夹同名，summary 是一句话、不超过 30 字（开场列表靠它）；requires 的模块要存在。"""
    bad = []
    names = {d.name for d in mods.iterdir() if d.is_dir() and not d.name.startswith(('_', '.'))} if mods.is_dir() else set()
    for d in sorted(mods.iterdir()) if mods.is_dir() else []:
        if not d.is_dir() or d.name.startswith(('_', '.')):
            continue
        f = d / 'module.json'
        try:
            m = json.loads(f.read_text(encoding='utf-8'))
        except (OSError, ValueError) as exc:
            bad.append(f'{d.name} 的 module.json 读不了（{exc}）')
            continue
        summ = str(m.get('summary') or '').strip()
        if m.get('name') != d.name:
            bad.append(f'{d.name} 的 module.json 里 name 不是 {d.name}')
        if not summ:
            bad.append(f'{d.name} 的 module.json 缺 summary（一句话说明它干什么）')
        elif len(summ) > SUMMARY_MAX or '\n' in summ:
            bad.append(f'{d.name} 的 summary 有 {len(summ)} 字，要一句话、不超过 {SUMMARY_MAX} 字')
        if 'requires' not in m:
            bad.append(f'{d.name} 的 module.json 缺 requires（没有依赖写 []）')
        for r in m.get('requires') or []:
            if r not in names:
                bad.append(f'{d.name} 依赖的 {r} 不存在')
        if not (d / 'README.md').is_file():
            bad.append(f'{d.name} 缺 README.md')
    gdir = mods / '_groups'
    for f in sorted(gdir.glob('*.json')) if gdir.is_dir() else []:
        try:
            g = json.loads(f.read_text(encoding='utf-8'))
        except (OSError, ValueError) as exc:
            bad.append(f'模块组 {f.stem} 读不了（{exc}）')
            continue
        summ = str(g.get('summary') or '').strip()
        if not summ or len(summ) > SUMMARY_MAX:
            bad.append(f'模块组 {f.stem} 的 summary 要一句话、不超过 {SUMMARY_MAX} 字')
        for x in g.get('modules') or []:
            if x not in names:
                bad.append(f'模块组 {f.stem} 里的 {x} 不存在')
        for x in g.get('includes') or []:
            if not (gdir / f'{x}.json').is_file():
                bad.append(f'模块组 {f.stem} 包含的组 {x} 不存在')
    return bad


def assemble(dst):
    """薄核心 + 所有模块的 root/ + 评测用的虚构数据，拼成一个“全装”的项目目录（保留占位，和模板里一样）。"""
    def put(src_root, rel):
        s, t = src_root / rel, dst / rel
        t.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(s, t)
    for p in TEMPLATE.rglob('*'):
        if p.is_file() and '__pycache__' not in p.parts:
            put(TEMPLATE, p.relative_to(TEMPLATE))
    for d in sorted(MODULES.glob('*/root')):
        for p in d.rglob('*'):
            if p.is_file() and '__pycache__' not in p.parts:
                put(d, p.relative_to(d))
    shutil.copyfile(BASE / 'tools' / 'fixture_shop.py', dst / 'knowledge' / 'tools' / 'fixture_shop.py')
    (dst / 'knowledge' / 'eval').mkdir(parents=True, exist_ok=True)
    shutil.copyfile(BASE / 'tools' / 'kb-eval' / 'queries.json', dst / 'knowledge' / 'eval' / 'queries.json')


def run_dir(py, d, env):
    p = subprocess.run([py, '-X', 'utf8', '-m', 'unittest', 'discover', '-s', '.', '-p', 'test_*.py'], cwd=str(d), env=env,
                       capture_output=True, stdin=subprocess.DEVNULL, timeout=900)
    tail = p.stderr.decode('utf-8', 'replace')
    m = re.search(r'Ran (\d+) tests?', tail)
    n = int(m.group(1)) if m else 0
    return p.returncode == 0 and n > 0, n, tail


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--python', default=sys.executable)
    a = ap.parse_args()
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError):
            pass
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', MODULES_LIBRARY=str(MODULES))
    failed, total = [], 0
    with tempfile.TemporaryDirectory() as td:
        full = Path(td) / 'full'
        assemble(full)
        owner = {}
        for d in sorted(MODULES.glob('*/root')):
            for p in d.rglob('test_*.py'):
                owner.setdefault(p.parent.relative_to(d).as_posix(), set()).add(d.parent.name)
        for d in sorted({p.parent for p in full.rglob('test_*.py')}):
            ok, n, tail = run_dir(a.python, d, env)
            rel = d.relative_to(full).as_posix()
            src = '、'.join(['核心'] * any((TEMPLATE / rel).glob('test_*.py')) + sorted(owner.get(rel, ())))
            total += n
            sys.stdout.write(('通过  ' if ok else '失败  ') + f'{rel}（{src}）：{n} 条\n')
            if not ok:
                failed.append(rel)
                sys.stdout.write(tail[-1500:] + '\n')
    for d in [BASE / 'legacy', BASE / 'user-level' / 'agent-kit'] + sorted(MODULES.glob('*/')):
        if not list(d.glob('test_*.py')):
            continue
        ok, n, tail = run_dir(a.python, d, env)
        total += n
        rel = d.relative_to(BASE).as_posix()
        sys.stdout.write(('通过  ' if ok else '失败  ') + f'{rel}：{n} 条\n')
        if not ok:
            failed.append(rel)
            sys.stdout.write(tail[-1500:] + '\n')
    bad_meta = check_module_meta(MODULES)
    if bad_meta:
        failed.append('模块简介')
        sys.stdout.write('失败  modules/：' + '；'.join(bad_meta) + '\n')
    else:
        sys.stdout.write('通过  modules/*/module.json 和 _groups/：每个都有一句话简介（不超过 30 字），依赖和组员都在\n')
    litter = sorted(p.relative_to(BASE).as_posix() for top in (TEMPLATE, BASE / 'legacy', BASE / 'tools', BASE / 'user-level' / 'agent-kit', MODULES)
                    for p in top.rglob('*') if p.name == '__pycache__' or p.suffix == '.pyc')
    if litter:
        failed.append('缓存文件')
        sys.stdout.write('失败  template/、legacy/、tools/、user-level/agent-kit/、modules/ 里有缓存文件，逐个删掉：' + '、'.join(litter[:8]) + '\n')
    sys.stdout.write(f'\n单元测试：共 {total} 条，' + ('全部通过' if not failed else '有失败：' + '、'.join(failed)) + '\n')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
