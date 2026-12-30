"""在独立临时目录验收 docs/START.md 所述的新建、守卫与总控流程。

  python -I -B -X utf8 tools/accept.py [--python PYTHON] [--keep] [--powershell]

默认使用 Python 新建。可在本机策略允许时显式选择 Windows PowerShell 包装器。
两路都不建仓；独立运行临时工程冒烟测试并检查模板发行文件前后是否一致。
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import re

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from smoke import host_event, isolated_env, temporary_parent

BASE = Path(__file__).resolve().parents[1]
RESULTS = []


def step(name, ok, detail=''):
    RESULTS.append((name, bool(ok)))
    sys.stdout.write(('通过  ' if ok else '失败  ') + name + (f'  ｜{detail}' if detail and not ok else '') + '\n')


def snapshot(root):
    out = {}
    def fail(exc):
        raise exc

    for base, dirs, files in os.walk(root, onerror=fail):
        dirs[:] = [name for name in dirs if name.casefold() != '.git']
        for name in dirs + files:
            if name.casefold() == '.git':
                continue
            p = Path(base) / name
            if p.is_symlink() or p.resolve() != p:
                raise ValueError('unexpected link in template')
            if p.is_file():
                out[p.relative_to(root).as_posix()] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


def run(args, cwd=None, stdin=None, env=None, timeout=600):
    p = subprocess.run(args, cwd=cwd, input=stdin.encode('utf-8') if stdin is not None else None, capture_output=True, timeout=timeout,
                       env=env if env is not None else isolated_env(Path(cwd).parent), stdin=subprocess.DEVNULL if stdin is None else None)
    return p.returncode, p.stdout.decode('utf-8', 'replace'), p.stderr.decode('utf-8', 'replace')


def guard(py, root, event, project_dir=None):
    request=host_event(project_dir or root,event,'tool.before')
    rc,out,err=run([py,'-I','-B',str(root/'.synapse'/'hooks'/'guard.py'),'--config',str(root/'project.json')],
                   stdin=json.dumps(request,ensure_ascii=False),cwd=root)
    try:
        answer=json.loads(out)
        if answer.get('schema')!='synapse-host-decision/1' or answer.get('decision') not in {'allow','deny','rewrite'}:
            raise ValueError('invalid neutral decision')
    except (ValueError,TypeError):
        raise ValueError('neutral guard decision missing or invalid') from None
    if rc != (2 if answer['decision'] == 'deny' else 0):
        raise ValueError('neutral guard decision and exit status disagree')
    if answer.get('reason') == 'invalid event or unavailable guard configuration':
        raise ValueError('neutral guard event failed validation')
    return answer


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--python', default=sys.executable)
    ap.add_argument('--keep', action='store_true')
    ap.add_argument('--powershell', action='store_true', help='使用本机策略允许的 Windows PowerShell 包装器')
    a = ap.parse_args()
    RESULTS.clear()
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError):
            pass
    py = str(Path(a.python).resolve())
    tmp = Path(tempfile.mkdtemp(dir=temporary_parent(), prefix='tpl-accept-'))
    root = tmp / '验收演示项目'
    try:
        before = snapshot(BASE)
        env = isolated_env(tmp)
        if a.powershell:
            cmd = ['powershell', '-NoProfile', '-NonInteractive', '-File', str(BASE / 'tools/new_project.ps1'),
                   '-Name', root.name, '-Path', str(root), '-Slug', 'accept-demo', '-Python', py,
                   '-Group', 'coordinator', '-NoGit', '-SkipSmoke']
        else:
            cmd = [py, '-I', '-B', '-X', 'utf8', str(BASE / 'tools/scaffold.py'),
                   '--name', root.name, '--path', str(root), '--slug', 'accept-demo', '--python', py,
                   '--group', 'coordinator', '--no-git']
        rc, out, err = run(cmd, cwd=tmp, env=env)
        created = rc == 0 and (root / 'project.json').is_file() and not (root / '.git').exists()
        if created and not a.powershell:
            info = json.loads(out)
            created = info['unfilled_placeholders'] == [] and info['kept_existing'] == [] and Path(info['root']) == root
        step(('PowerShell' if a.powershell else 'Python') + ' 新建独立工程，不初始化版本库',
             created, out[-450:] + err[-300:])
        if not created:
            return 1
        rc, out, err = run([py, '-I', '-B', '-X', 'utf8', str(BASE / 'tools/smoke.py'),
                            '--python', py, '--target', str(root)], cwd=tmp, env=env)
        step('独立冒烟与新工程只读核验全过', rc == 0 and re.search(r'冒烟自测：([1-9]\d*)/\1 通过', out),
             '\n'.join(line for line in out.splitlines() if line.startswith(('失败', '冒烟自测：'))) + err[-300:])
        after = snapshot(BASE)
        changed = sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))
        step(f'模板目录生成前后哈希一致（共 {len(before)} 个文件）', not changed, '变了的：' + '、'.join(changed[:8]))

        conf = json.loads((root / 'project.json').read_text(encoding='utf-8'))
        step('coordinator：装了 basic 加派活护栏和度量', sorted(conf.get('modules') or {}) == ['autocommit', 'count', 'dispatch', 'inbox', 'kb', 'tasks'],
             str(sorted(conf.get('modules') or {})))
        agents = (root / 'AGENTS.md').read_text(encoding='utf-8')
        step('新项目的配置把模板目录登记为只读', conf['guard']['readonly_paths'] == [BASE.as_posix() + '/**']
             and conf['guard']['readonly_exempt_when_project_in'] == [BASE.as_posix()], str(conf['guard'].get('readonly_paths')))
        step('新项目的 AGENTS.md 写明模板正本只读、工作在自己目录里做', BASE.as_posix() in agents and root.as_posix() in agents and '模板正本只读' in agents)
        left = [p.relative_to(root).as_posix() for p in root.rglob('*') if p.is_file() and p.suffix in ('.md', '.json') and re.search(r'\{\{(?:TEMPLATE_ROOT|PROJECT_ROOT(?:_FWD)?|PROJECT_NAME|PROJECT_SLUG|PYTHON(?:_FWD)?)\}\}', p.read_text(encoding='utf-8'))]
        step('没有漏换的占位', not left, str(left))

        ev = {'session_id': 's', 'cwd': str(root), 'event': 'tool.before'}
        out = guard(py, root, {**ev, 'name': 'Write', 'input': {'file_path': str(BASE / 'template' / 'AGENTS.md'), 'content': 'x'}})
        step('守卫：新项目的会话改模板文件被拒，理由里说了该怎么办', out['decision']=='deny' and '只读' in out.get('reason','') and 'tools/new_project.ps1' in out['reason'], out)
        out = guard(py, root, {**ev, 'name': 'Bash', 'input': {'command': f'cd "{BASE.as_posix()}" && echo x > README.md'}})
        step('守卫：命令里先 cd 进模板目录再写，照样被拒', out['decision']=='deny', out)
        out = guard(py, root, {**ev, 'cwd': str(BASE), 'name': 'Write', 'input': {'file_path': 'README.md', 'content': 'x'}}, project_dir=root)
        step('守卫：壳的当前目录在模板里、但会话属于新项目，照样被拒', out['decision']=='deny', out)
        out = guard(py, root, {**ev, 'name': 'Read', 'input': {'file_path': str(BASE / 'README.md')}})
        step('守卫：读模板放行', out['decision']=='allow', out)
        out = guard(py, root, {**ev, 'name': 'PowerShell', 'input': {
            'command': f'powershell -NoProfile -File "{BASE / "tools/new_project.ps1"}" -Name x -Path "{tmp / "other"}" -Slug x -NoGit'}})
        step('守卫：运行 tools/new_project.ps1 放行', out['decision']=='allow', out)
        out = guard(py, root, {**ev, 'name': 'Write', 'input': {'file_path': str(root / 'AGENTS.md'), 'content': 'x'}})
        step('守卫：在自己的项目里写放行', out['decision']=='allow', out)
        out = guard(py, root, {**ev, 'cwd': str(BASE), 'name': 'Write', 'input': {'file_path': str(BASE / 'README.md'), 'content': 'x'}}, project_dir=BASE)
        step('守卫：开在模板目录里的维护会话可以改模板', out['decision']=='allow', out)

        kb = [py, '-I', '-B', '-X', 'utf8', str(root / 'knowledge' / 'tools' / 'kb.py')]
        rc, out, err = run(kb + ['decide', '--topic', 'demo/name', '--new-topic', '项目叫什么', '--title', '项目叫验收演示项目', '--authority', 'user',
                                 '--quote', '就叫验收演示项目吧', '--statement', '项目名定为验收演示项目。', '--values', '无'], cwd=str(root))
        did = json.loads(out)['id'] if rc == 0 else ''
        built, _, _ = run(kb + ['build'], cwd=str(root))
        rc, out, err = run(kb + ['query', '项目叫什么'], cwd=str(root))
        step('总控：记决定并查到', built == rc == 0 and bool(did) and did in out, out + err)
        inbox = [py, '-I', '-B', '-X', 'utf8', str(root / 'ops' / 'inbox.py')]
        sent, _, _ = run(inbox + ['send', '--task', '子线甲', '--status', 'DONE', '--summary', '做完了，结果在某文件'], cwd=str(root))
        rc, out, err = run(inbox + ['wait', '--once'], cwd=str(root))
        rc2, dig, _ = run(inbox + ['digest', '--show'], cwd=str(root))
        step('总控：子线报“完成”不叫醒等待，只进汇总', sent == rc2 == 0 and rc == 3 and out.strip() == '' and '子线甲' in dig, f'rc={rc} out={out} digest={dig}')
        sent, _, _ = run(inbox + ['send', '--task', '子线乙', '--status', 'NEED_DECISION', '--summary', '要定一件事'], cwd=str(root))
        rc0, unread, _ = run(inbox + ['unread', '--json'], cwd=root)
        rc1, pending, _ = run(inbox + ['pending', '--json'], cwd=root)
        step('旧状态仅投递给直属总控，不产生审批单', sent == rc0 == rc1 == 0
             and json.loads(pending)['open'] == 0 and any(item.get('task') == '子线乙' and item.get('status') == 'BLOCKED'
             and item.get('to') == 'coordinator' for item in json.loads(unread)['items']))
        rc, out, err = run(inbox + ['wait', '--once'], cwd=str(root), timeout=200)
        step('总控：子线阻塞唤醒等待', rc == 0 and '要定一件事' in out, f'rc={rc} out={out}{err}')
        tasks = [py, '-I', '-B', '-X', 'utf8', str(root / 'ops' / 'tasks.py')]
        added, _, _ = run(tasks + ['add', '--due', '2000-01-01T00:00Z', '--what', '到点要做的事', '--owner', '子线甲'], cwd=str(root))
        rc, out, err = run(tasks + ['due'], cwd=str(root))
        step('总控：待办到期能看到', added == rc == 0 and '到点要做的事' in out, out + err)
        for rel in ('.synapse/skills/coordinator/SKILL.md', '.synapse/skills/dispatch/SKILL.md', '.synapse/skills/handover/SKILL.md', '.synapse/skills/kb/SKILL.md'):
            text = (root / rel).read_text(encoding='utf-8')
            step(f'skill 文件格式：{rel}', text.startswith('---\nname: ' + Path(rel).parent.name + '\n'))
        coord = (root / '.synapse' / 'skills' / 'coordinator' / 'SKILL.md').read_text(encoding='utf-8')
        step('总控技能说明分工、授权范围及回执路径', all(k in coord for k in
             ('## 选择执行端', '直属上级', '冻结输入', '写入集', '只向 coordinator 投递', '收件箱不能代办审批')))
        final = snapshot(BASE)
        changed = sorted(k for k in set(before) | set(final) if before.get(k) != final.get(k))
        step('全部走完以后模板目录哈希仍然一致', not changed, '变了的：' + '、'.join(changed[:8]))
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, subprocess.SubprocessError) as exc:
        step('验收入口或返回值异常', False, str(exc))
    finally:
        if a.keep:
            sys.stdout.write(f'临时项目留在 {root}\n')
        else:
            shutil.rmtree(tmp, ignore_errors=True)
    failed = [n for n, ok in RESULTS if not ok]
    sys.stdout.write(f'\n验收：{len(RESULTS) - len(failed)}/{len(RESULTS)} 通过' + ('' if not failed else '；失败：' + '、'.join(failed)) + '\n')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
