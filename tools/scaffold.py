"""按模板生成一个新项目的协作骨架。由 tools/new_project.ps1 调用，也可以直接运行。

  python scaffold.py --name <项目名> --path <项目根目录> [--slug <通道名>] [--python <python.exe>]
                     [--group <组名>|none] [--modules <模块,模块>] [--collab [--collab-dir <协作区目录>]]
  python scaffold.py --list          列出模板里的模块组和模块（新建前问用户装哪个组时用）

做什么：把 template/ 下的薄核心复制到目标目录，替换占位（项目名、路径、python），再装模块组（缺省 basic）和
--modules 列的模块（等于在项目里运行 ops/module.py install-group / install）。--group none 不选模块组，正常新建仍会生成工程套件。
测试文件（test_*.py）留在模板里，不复制进项目。
本地 git：目标目录还不在任何 git 仓库里、git 可用、又不在云同步目录里时，自动 git init（不提交）；--no-git 跳过。
  原因：发布包要记 commit，几条线要各开分支，改动要有 diff。云同步目录里不放 .git（同步会弄坏它）。
加 --collab：生成完再装 collab 可选模块（modules/collab/，等于在项目里运行 ops/module.py install collab），
  --collab-dir 写进它的配置。兼容旧参数；新做法是需要时在项目里一句话装模块。
目标须为尚不存在的新路径或空目录。非空目录不能原地安装、升级或重复补齐。新建请勿使用 --force。
"""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys

TEMPLATE = Path(__file__).resolve().parents[1] / 'template'
TEXT_SUFFIXES = {'.md', '.json', '.txt'}
DEFAULT_GROUP = 'basic'
SKIP_DIRS = {'__pycache__'}


def slugify(name):
    s = re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')
    return s[:30] or 'project'


def fill(text, values, as_json):
    for key, value in values.items():
        token = '{{' + key + '}}'
        if token in text:
            text = text.replace(token, json.dumps(value, ensure_ascii=False)[1:-1] if as_json else value)
    return text


SYNCED = ('onedrive', 'sharepoint', 'dropbox', 'google drive', 'googledrive', 'icloud')


def git_init(root):
    """返回一句说明。只在不在仓库里、git 可用、不在云同步目录里时 init。"""
    if shutil.which('git') is None:
        return '没装 git，跳过本地版本库（装上以后在项目根运行 git init）'
    if any(part.lower().startswith(SYNCED) for part in root.parts):
        return '项目在云同步目录里，不建 .git（同步会弄坏它）；要版本管理就把项目放到本机目录'
    p = subprocess.run(['git', '-C', str(root), 'rev-parse', '--show-toplevel'], capture_output=True)
    if p.returncode == 0:
        return '已经在 git 仓库里：' + p.stdout.decode('utf-8', 'replace').strip()
    p = subprocess.run(['git', 'init', str(root)], capture_output=True)
    return '已建本地 git 仓库（没提交；第一次提交前看一眼 .gitignore）' if p.returncode == 0 else 'git init 失败：' + p.stderr.decode('utf-8', 'replace')[:200]


def rights_bundle():
    """Check all distribution texts before creating any project files."""
    rights = {}
    for name in ('LICENSE', 'docs/LICENSE.zh-CN.md', 'docs/THIRD-PARTY.md'):
        src = TEMPLATE.parent / name
        if src.is_symlink() or src.resolve() != src or not src.is_file():
            raise ValueError('invalid rights source: ' + name)
        raw = src.read_bytes()
        if not raw.strip():
            raise ValueError('empty rights source: ' + name)
        rights[name] = raw
    return rights


def project_file_count(root):
    """Count regular files after generation, excluding Git metadata and links."""
    count = 0
    with os.scandir(root) as entries:
        for entry in entries:
            if entry.name.casefold() == '.git':
                continue
            info = entry.stat(follow_symlinks=False)
            if getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                continue
            if stat.S_ISDIR(info.st_mode):
                count += project_file_count(entry.path)
            elif stat.S_ISREG(info.st_mode):
                count += 1
    return count


def scaffold(name, path, slug=None, python=None, force=False, collab=False, collab_dir=None, git=True, group=DEFAULT_GROUP, modules=(), *, version=None, selection=None):
    requested = Path(path).absolute()
    root = requested.resolve()
    if requested.is_symlink() or root != requested or (root.exists() and (not root.is_dir() or any(root.iterdir()))):
        raise SystemExit('NEW_PROJECT_REQUIRED: use a fresh empty directory; existing installations are not migrated')
    # engineering-kit 0.4.5
    fresh_kit = not force and not Path(path).is_symlink() and (not root.exists() or (root.is_dir() and not any(root.iterdir())))
    try:
        rights = rights_bundle()
    except (OSError, ValueError) as exc:
        raise SystemExit('reviewed rights bundle is unavailable') from exc
    import runpy
    helper = TEMPLATE.parent / 'tools/installation_version.py'
    if not helper.is_file() or helper.is_symlink() or helper.resolve() != helper:
        raise SystemExit('INVALID_VERSION_HELPER')
    try:
        api = runpy.run_path(str(helper))
        if selection is not None and version is not None:
            raise ValueError('AMBIGUOUS_VERSION')
        version_files = (api['legacy_files'](version) if selection is None
                         else api['version_files'](selection))
    except (OSError, ValueError) as exc:
        raise SystemExit('Expected the local Synapse version and its matching version tool') from exc
    slug = slug or slugify(name)
    if not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,30}', slug):
        raise SystemExit('通道名 slug 只能用小写字母、数字、短横线：' + slug)
    python = str(Path(python or sys.executable).resolve())
    quoted = f'"{python}"' if ' ' in python else python
    values = {'PROJECT_NAME': name, 'PROJECT_SLUG': slug, 'PROJECT_ROOT': str(root), 'PYTHON': python,
              'PROJECT_ROOT_FWD': root.as_posix(), 'PYTHON_FWD': Path(python).as_posix(),
              'TEMPLATE_ROOT': TEMPLATE.parent.as_posix()}
    # 文档里的路径一律写正斜杠：智能体会把这些路径抄进命令、任务书和文件，反斜杠在 shell 里是转义符（\0、\n、\a 会被吃掉）
    quoted = quoted.replace('\\', '/')
    md_values = dict(values, PYTHON=quoted, PROJECT_ROOT=root.as_posix(), TEMPLATE_ROOT=TEMPLATE.parent.as_posix())
    created, kept = [], []
    for src in sorted(TEMPLATE.rglob('*')):
        rel = src.relative_to(TEMPLATE)
        if src.name.casefold() in {'desktop.ini', 'thumbs.db', '.ds_store'}:
            continue
        if any(part in SKIP_DIRS for part in rel.parts) or src.suffix == '.pyc' or src.name.startswith('test_'):
            continue
        dst = root / rel
        if src.is_dir():
            dst.mkdir(parents=True, exist_ok=True)
            continue
        if dst.exists() and (not force or rel.parts[:2] == ('licenses','synapse')):
            kept.append(rel.as_posix())
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        if src.suffix.lower() in TEXT_SUFFIXES:
            text = src.read_text(encoding='utf-8-sig')
            is_json = src.suffix.lower() == '.json'
            dst.write_text(fill(text, values if is_json else md_values, is_json), encoding='utf-8', newline='\n')
        else:
            shutil.copyfile(src, dst)
        created.append(rel.as_posix())
    for rel, payload in version_files.items():
        dest = root / rel
        with dest.open('xb') as out:
            out.write(payload)
        if dest.read_bytes() != payload:
            raise SystemExit('VERSION_READBACK_FAILED')
        created.append(rel)
    rights_folder = root / 'licenses' / 'synapse'
    rights_folder.mkdir(parents=True,exist_ok=True)
    for rights_name,rights_bytes in rights.items():
        dest = rights_folder / rights_name
        dest.parent.mkdir(parents=True,exist_ok=True)
        with dest.open('xb') as rights_output:
            rights_output.write(rights_bytes)
        created.append('licenses/synapse/'+rights_name)
    if fresh_kit and 'AGENTS.md' in created and not kept:
        bridge = Path(__file__).resolve().parents[1] / 'engineering-kit' / '0.4.5' / 'bridge.py'
        runpy.run_path(str(bridge))['prepare'](root)
    git_note = git_init(root) if git else '按 --no-git 跳过本地 git'
    modules_out = []
    py_run = [python, '-I', '-B', str(root / 'ops' / 'module.py')]
    steps = []
    if group and group != 'none':
        steps.append(['install-group', group])
    mods = [m for m in modules if m and m != 'collab'] + (['collab'] if collab or 'collab' in modules else [])
    for m in mods:
        steps.append(['install', m] + (['--set', f'dir={Path(collab_dir).as_posix()}'] if m == 'collab' and collab_dir else []))
    for args in steps:
        p = subprocess.run(py_run + args, capture_output=True, timeout=300, stdin=subprocess.DEVNULL,
                           creationflags=(subprocess.CREATE_NO_WINDOW if sys.platform == 'win32' else 0))
        if fresh_kit and p.returncode:
            raise SystemExit('新建项目模块未成功，检查原模块与兼容性，勿将本目录认作已完成。')
        modules_out.append((p.stdout + p.stderr).decode('utf-8', 'replace').strip())
    if fresh_kit and 'AGENTS.md' in created and not kept:
        created.extend(runpy.run_path(str(bridge))['upgrade'](root))
        modules_out.append('Engineering Kit 0.4.5 / ENGINEERING-KIT.md')
    leftovers = []
    for rel in created:
        p = root / rel
        if p.suffix.lower() in TEXT_SUFFIXES and re.search(r'\{\{[A-Z_]+\}\}', p.read_text(encoding='utf-8')):
            leftovers.append(rel)
    return {'root': str(root), 'name': name, 'slug': slug, 'python': python, 'created': project_file_count(root), 'kept_existing': kept,
            'unfilled_placeholders': leftovers, 'group': group or 'none', 'modules': modules_out, 'git': git_note}


def list_library():
    """新建前用：模板里有哪些模块组和模块（一个一行）。"""
    import json as _j
    lib = TEMPLATE.parent / 'modules'
    lines = ['模块组（默认 basic；none 不选模块组，正常新建仍生成工程套件）：']
    for f in sorted((lib / '_groups').glob('*.json')):
        g = _j.loads(f.read_text(encoding='utf-8'))
        mods, seen = [], set()

        def expand(name, g=None):
            d = g or _j.loads((lib / '_groups' / f'{name}.json').read_text(encoding='utf-8'))
            for inc in d.get('includes') or []:
                expand(inc)
            for m in d.get('modules') or []:
                if m not in seen:
                    seen.add(m)
                    mods.append(m)
        expand(f.stem, g)
        lines.append(f'- {f.stem} —— {g.get("summary", "")} —— {"、".join(mods)}')
    lines.append('模块：')
    for d in sorted(p for p in lib.iterdir() if p.is_dir() and not p.name.startswith(('_', '.')) and (p / 'module.json').is_file()):
        m = _j.loads((d / 'module.json').read_text(encoding='utf-8'))
        req = m.get('requires') or []
        lines.append(f'- {d.name} —— {m.get("summary", "")}' + (f'（依赖 {"、".join(req)}）' if req else ''))
    return '\n'.join(lines)


def main(*, selection=None):
    ap = argparse.ArgumentParser(description='按模板生成新项目的协作骨架')
    ap.add_argument('--name')
    ap.add_argument('--version', action='append', help='仅比对本地套件精确版本，例如 v0.4.5')
    ap.add_argument('--path')
    ap.add_argument('--list', action='store_true', help='列出模块组和模块')
    ap.add_argument('--group', default=DEFAULT_GROUP, help='装哪个模块组，缺省 basic；none 不选模块组，正常新建仍生成工程套件')
    ap.add_argument('--modules', default='', help='另外再装的模块，逗号分隔')
    ap.add_argument('--slug')
    ap.add_argument('--python')
    ap.add_argument('--force', action='store_true', help='兼容参数，新建勿用。不能放行非空目录，会跳过工程套件和部分失败检查')
    ap.add_argument('--collab', action='store_true', help='兼容旧参数：生成完再装 collab 可选模块')
    ap.add_argument('--no-git', action='store_true', help='不自动 git init')
    ap.add_argument('--collab-dir', help='协作区目录（相对项目根或绝对路径），缺省 <项目根>/collab')
    a = ap.parse_args()
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError):
            pass
    if a.version and (len(a.version) != 1 or a.version[0] not in ('v0.4.5', '0.4.5')):
        ap.error('仅接受一次本地版本号 v0.4.5 或 0.4.5')
    if a.list:
        print(list_library())
        return 0
    if not a.name or not a.path:
        ap.error('要给 --name 和 --path（或者 --list）')
    mods = [x.strip() for x in a.modules.split(',') if x.strip()]
    print(json.dumps(scaffold(a.name, a.path, a.slug, a.python, a.force, a.collab, a.collab_dir, not a.no_git, a.group, mods,
                              version=a.version[0] if a.version else None, selection=selection),
                     ensure_ascii=False, indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main())
