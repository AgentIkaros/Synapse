"""没装 collab 模块时 cloudsafe.py 的替身：一律按“没开协作”处理。只用标准库。

kb.py、decisions.py、worklog.py 先 `import cloudsafe`，找不到（没装 collab）才用这个文件。
装了 collab 模块，真正的 knowledge/tools/cloudsafe.py 会放进来，这个文件就不再被用到。
"""
from pathlib import Path

REFUSE_TIP = '没装 collab 模块，没有协作区，不用做上云检查。'
DEFAULT_PRIVATE = 'knowledge/_private'


def conf(root):
    root = Path(root).resolve() if root else Path('.').resolve()
    return {'enabled': False, 'dir': root / 'collab', 'private_dir': DEFAULT_PRIVATE, 'member': '', 'allow_marker': 'cloudsafe:ok',
            'extra_path_patterns': []}


def enabled(root):
    return False


def collab_dir(root):
    return conf(root)['dir']


def in_collab(root, path):
    return False


def scan_text(text, suffix='', oral=True, root=None):
    return []


def describe(hits, rel, limit=12):
    return ''


def refuse_if_dirty(text, rel, suffix=None, oral=True, root=None):
    return []


def guard(texts, rel, root, target=None, exc=ValueError):
    return []


def check_files(root, paths):
    return {}


def private_dir(root, required=True):
    """别人在协作项目里记的决定可能带 local_ref：本机有缺省私有目录就照常给出，没有返回 None。"""
    p = Path(root).resolve() / DEFAULT_PRIVATE
    if p.is_dir():
        return p
    if required:
        raise ValueError('这个项目没装 collab 模块，没有本机私有目录；要分开存原话，先 ops/module.py install collab')
    return None


def write_private(root, rid, sections, note=None):
    if not any((t or '').strip() for _, t in sections):
        return None
    raise ValueError('这个项目没装 collab 模块，没有本机私有目录；要分开存原话，先 ops/module.py install collab')
