"""Version selection for a local installation. Never infer distribution provenance from a tag."""
import ast
import json
from pathlib import Path
import runpy
import stat

HERE = Path(__file__).resolve().parent
CHECK = HERE / 'release_check.py'
VERSION = '0.4.5'
TAG = 'v' + VERSION


def require(ok, code):
    if not ok:
        raise ValueError(code)


def _regular(file):
    meta = file.lstat()
    require(stat.S_ISREG(meta.st_mode) and meta.st_nlink == 1 and file.resolve() == file
            and not getattr(meta, 'st_file_attributes', 0) & 0x400, 'INVALID_VERSION_SOURCE')
    return file.read_bytes()


def _resolver():
    # Inspect the static kit declaration only. Never execute an existing project's code.
    src = _regular(HERE.parent / 'engineering-kit' / VERSION / 'kit/kit.py')
    declarations = [n.value.value for n in ast.parse(src).body
                    if isinstance(n, ast.Assign) and isinstance(n.value, ast.Constant)
                    and any(isinstance(t, ast.Name) and t.id == 'VERSION' for t in n.targets)]
    require(declarations == [VERSION], 'KIT_VERSION_MISMATCH')
    _regular(CHECK)
    api = runpy.run_path(str(CHECK))
    require(api.get('LOCAL_VERSION') == VERSION, 'VERSION_TOOL_MISMATCH')
    return api


def _record(api, mode):
    local = api['local_info'](VERSION)
    expected = dict(status='local', source='local_bundle', version=VERSION, tag=TAG,
                    repository='AgentIkaros/Synapse', release_verified=False, latest_verified=False)
    require(all(local.get(k) == v for k, v in expected.items()), 'INVALID_LOCAL_VERSION')
    requested = {'local': None, 'exact': TAG, 'latest': 'latest'}
    require(mode in requested, 'INVALID_VERSION_MODE')
    message = ('本轮正式发布元数据与本地版本号一致。两个 verified 标记为 false，'
               '本地套件字节的发布来源和是否为最新正式包均未独立验证。'
               if mode == 'latest' else local['message'])
    return dict(expected, schema='synapse-version/1', mode=mode, requested=requested[mode],
                matched_release=TAG if mode == 'latest' else None, message=message)


def choose(requested=None, allow_network=False):
    if requested == 'latest':
        require(allow_network, 'RELEASE_NETWORK_PERMISSION_REQUIRED')
        api = _resolver()
        release = api['resolve'](version=None, local_version=VERSION, allow_network=True)
        require(release.get('status') == 'release' and release.get('source') == 'github_release'
                and release.get('release_verified') is True and release.get('latest_verified') is True
                and release.get('asset_available') is True, 'LATEST_RELEASE_UNVERIFIED')
        require(release.get('version') == VERSION and release.get('tag') == TAG,
                'LATEST_VERSION_MISMATCH')
        return _record(api, 'latest')
    require(not allow_network, 'NETWORK_ONLY_FOR_LATEST')
    require(requested in (None, VERSION, TAG), 'REQUESTED_VERSION_MISMATCH')
    return _record(_resolver(), 'local' if requested is None else 'exact')


def version_files(record):
    # Only a closed, local schema may pass from configure into the scaffold process.
    require(isinstance(record, dict) and isinstance(record.get('mode'), str)
            and record == _record(_resolver(), record['mode']), 'INVALID_VERSION_RECORD')
    data = (json.dumps(record, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
    return {'ops/release_check.py': _regular(CHECK), 'ops/synapse-version.json': data}


def legacy_files(requested=None, installed=VERSION):
    require(installed == VERSION, 'KIT_VERSION_MISMATCH')
    return version_files(choose(requested))
