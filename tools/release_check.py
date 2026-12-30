"""Read-only Synapse release and version checks. No download, migration or login.

Use --local for this copy, or --allow-network for one anonymous metadata request.
At the kit root, --project accepts only an explicitly authorized project root.
The caller must first verify that reading its public version records is permitted.
"""
import argparse
from datetime import datetime, timezone
import http.client
import json
import os
from pathlib import Path
import re
import ssl
import stat
import sys

LOCAL_VERSION = '0.4.5'
REPOSITORY = 'AgentIkaros/Synapse'
WEB = 'https://github.com/' + REPOSITORY
API = 'https://api.github.com/repos/' + REPOSITORY + '/releases/'
NUMBER = r'(?:0|[1-9][0-9]{0,8})'
STABLE = re.compile(rf'v?({NUMBER}\.{NUMBER}\.{NUMBER})')
RECORD = 'synapse-version.json'
NONFINAL = re.compile(r'(?i)\b(?:preview|pre[- ]?release|alpha|beta|rc|nightly|snapshot|draft|'
                      r'release candidate|canary|dev)(?:[. -]?\d+)?\b|预览|预发布|候选版|测试版|草稿')
MESSAGES = {
    'network_not_authorized': '未获联网授权，没有查询正式发布。可用 --local 仅查本地版本。',
    'not_found': '未查到所请求的正式发布，或仓库当前不可见。未改用其他版本。',
    'not_official': '无法核实为指定仓库的正式稳定版。未改用其他版本。',
    'unavailable': '正式发布信息暂不可用。未重试，也未改用其他来源。',
    'invalid_version': '请使用 latest 或正式版本号，例如 v0.4.5。',
    'invalid_record': '无法核实本地版本记录，未联网，也未改动工程。',
    'unknown': '未找到可核实的版本声明。本地版本未知，未联网，未推测或升级。',
    'invalid_arguments': '请核对参数。仅查本地用 --local，获准联网后才用 --allow-network。',
}


def _error(status):
    return dict(status=status, repository=REPOSITORY, release_verified=False,
                latest_verified=False, asset_available=False, message=MESSAGES[status])


def _version(value):
    m = isinstance(value, str) and STABLE.fullmatch(value)
    return m.group(1) if m else None


def local_info(version=LOCAL_VERSION):
    """Version of this local copy. This cannot establish its acquisition history."""
    number = _version(version)
    if not number:
        return _error('invalid_version')
    return dict(status='local', repository=REPOSITORY, source='local_bundle',
                version=number, tag='v' + number, release_verified=False,
                latest_verified=False, message='仅核对本地版本声明，未核验来源或是否最新。')


def _unique(fields):
    data = dict(fields)
    if len(data) != len(fields):
        raise ValueError('DUPLICATE_FIELD')
    return data


def _request(url):
    """No credentials, cookies, proxy discovery, redirects, archives or retries."""
    if not url.startswith(API):
        raise ValueError('BAD_ENDPOINT')
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs()
    conn = http.client.HTTPSConnection('api.github.com', timeout=8, context=context)
    try:
        conn.request('GET', url[len('https://api.github.com'):], headers={
            'Accept': 'application/vnd.github+json', 'User-Agent': 'Synapse-release-check'})
        response = conn.getresponse()
        if response.status == 404:
            return None
        if response.status != 200 or response.getheader('Content-Type', '').split(';')[0].strip() != 'application/json':
            raise ValueError('METADATA_UNAVAILABLE')
        limit = 512 * 1024
        raw = response.read(limit + 1)
        if len(raw) > limit:
            raise ValueError('METADATA_LIMIT')
        return json.loads(raw.decode('utf-8'), object_pairs_hook=_unique)
    finally:
        conn.close()


def _published(value):
    if not isinstance(value, str) or not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z', value):
        return False
    try:
        date = datetime.fromisoformat(value[:-1] + '+00:00')
    except ValueError:
        return False
    return date <= datetime.now(timezone.utc)


def _asset(release, tag):
    name = 'Synapse-' + tag + '.zip'
    url = WEB + '/releases/download/' + tag + '/' + name
    assets = release.get('assets')
    if not isinstance(assets, list):
        return None
    matches = [a for a in assets if isinstance(a, dict) and a.get('name') == name]
    if len(matches) != 1:
        return None
    item = matches[0]
    if (item.get('state') != 'uploaded' or item.get('browser_download_url') != url
            or type(item.get('size')) is not int or item['size'] <= 0):
        return None
    return url


def resolve(version=None, *, local_version=LOCAL_VERSION, allow_network=False, fetch=None):
    """Return metadata only. Tests may inject fetch(absolute_api_url) -> dict or None."""
    local = _version(local_version)
    latest = version is None or version == 'latest'
    requested = None if latest else _version(version)
    if not local or (not latest and not requested):
        return _error('invalid_version')
    if allow_network is not True:
        return _error('network_not_authorized')
    endpoint = API + ('latest' if latest else 'tags/v' + requested)
    try:
        release = (fetch if fetch is not None else _request)(endpoint)
    except (OSError, ValueError, http.client.HTTPException, RecursionError, OverflowError):
        return _error('unavailable')
    if release is None:
        return _error('not_found')
    if not isinstance(release, dict):
        return _error('not_official')
    tag = release.get('tag_name')
    number = _version(tag)
    title = release.get('name') or ''
    if (not number or tag != 'v' + number or (requested and number != requested)
            or not isinstance(title, str) or NONFINAL.search(title)
            or release.get('draft') is not False or release.get('prerelease') is not False
            or not _published(release.get('published_at'))
            or release.get('html_url') != WEB + '/releases/tag/' + tag):
        return _error('not_official')
    asset = _asset(release, tag)
    newer = tuple(map(int, number.split('.'))) > tuple(map(int, local.split('.')))
    if not asset:
        note = '已核到正式发布元数据，但未核到匹配的发行 ZIP 附件。不会改用源码归档。'
    elif newer:
        note = '所查正式版比本地声明更新。保留现有工程，可另行审阅发布说明并在独立目录评估。'
    else:
        note = '所查正式版不高于本地声明。没有修改现有工程。'
    return dict(status='release' if asset else 'asset_unavailable', source='github_release',
                repository=REPOSITORY, local_version=local, version=number, tag=tag,
                release_verified=True, latest_verified=latest, published_at=release['published_at'],
                release_url=release['html_url'], asset_available=bool(asset), asset_url=asset,
                update_available=bool(asset and newer), message=note + ' 仅核对元数据，未验证本地文件来源或内容。')


def _check_location(path, *, directory):
    info = path.lstat()
    # Windows hidden, system, reparse, offline and recall-on-access placeholders.
    attrs = getattr(info, 'st_file_attributes', 0)
    if attrs & 0x441406 or stat.S_ISLNK(info.st_mode):
        raise ValueError('UNSAFE_RECORD')
    if directory:
        if not stat.S_ISDIR(info.st_mode):
            raise ValueError('UNSAFE_DIRECTORY')
    elif not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > 16384:
        raise ValueError('UNSAFE_RECORD')
    return info


def _root(path):
    root = Path(path)
    if not root.is_absolute() or not root.name or root.anchor.startswith(('//', '\\\\')):
        raise ValueError('INVALID_ROOT')
    for p in (*reversed(root.parents), root):
        if p == Path(root.anchor):
            continue
        if (p.name.startswith('.') or p.name != p.name.rstrip(' .') or ':' in p.name
                or p.name.casefold() in {'private', 'persona', '_bridge', 'credentials', 'secrets',
                                         'logs', 'history', 'sessions', '私密', '凭据', '人设', '日志'}):
            raise ValueError('UNSAFE_ROOT')
        _check_location(p, directory=True)
    return root


def _read(path):
    before = _check_location(path, directory=False)
    with path.open('rb') as stream:
        if not os.path.samestat(before, os.fstat(stream.fileno())):
            raise ValueError('RECORD_CHANGED')
        raw = stream.read(16385)
    if len(raw) != before.st_size or not os.path.samestat(before, path.lstat()):
        raise ValueError('RECORD_CHANGED')
    data = json.loads(raw.decode('utf-8-sig'), object_pairs_hook=_unique)
    if not isinstance(data, dict):
        raise ValueError('RECORD_INVALID')
    return data


def _installed(data, *, self_check):
    number = _version(data.get('version'))
    if not number or (self_check and number != LOCAL_VERSION):
        return _error('invalid_record')
    expected = local_info(number)
    for field in ('status', 'source', 'repository', 'version', 'tag'):
        if data.get(field) != expected[field]:
            return _error('invalid_record')
    tag = expected['tag']
    modes = {'local': (None, None), 'exact': (tag, None), 'latest': ('latest', tag)}
    mode = data.get('mode')
    if (data.get('schema') != 'synapse-version/1'
            or data.get('release_verified') is not False or data.get('latest_verified') is not False
            or not isinstance(mode, str) or mode not in modes
            or 'requested' not in data or 'matched_release' not in data
            or (data['requested'], data['matched_release']) != modes[mode]):
        return _error('invalid_record')
    return dict(expected, mode=mode, requested=data['requested'], matched_release=data['matched_release'])


def project_info(project, *, self_check=False):
    """Never look elsewhere for an installation, and never execute project files."""
    try:
        root = _root(project)
        try:
            _check_location(root / 'ops', directory=True)
            record = _read(root / 'ops' / RECORD)
        except FileNotFoundError:
            if self_check:
                return _error('invalid_record')
            try:
                profile = _read(root / 'profile.json')
            except FileNotFoundError:
                return _error('unknown')
            version = _version(profile.get('kit_version'))
            if not version:
                return _error('unknown')
            result = local_info(version)
            result.update(source='legacy_profile', message='仅核到旧工程的 kit_version 声明，未核验来源或新旧。')
            return result
        return _installed(record, self_check=self_check)
    except (OSError, ValueError, RecursionError, OverflowError):
        return _error('invalid_record')


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError('INVALID_ARGUMENTS')


def check(argv, *, fetch=None):
    parser = _Parser(allow_abbrev=False, description='只查本地声明或正式发布元数据，不执行升级。')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--local', action='store_true', help='仅核本地版本，不联网')
    mode.add_argument('--allow-network', action='store_true', help='授权单次匿名 GitHub 发布元数据查询')
    parser.add_argument('--version', help='latest 或 vX.Y.Z，指定版不查询其他版本')
    parser.add_argument('--project', help='只在套件使用，须已获准读取该工程的公开版本声明，使用绝对路径')
    if any(sum(item.split('=', 1)[0] == key for item in argv) > 1 for key in ('--project', '--version')):
        return _error('invalid_arguments')
    try:
        args = parser.parse_args(argv)
    except ValueError:
        return _error('invalid_arguments')
    folder = Path(__file__).absolute().parent
    installed = folder.name.casefold() == 'ops'
    if ((args.local and args.version is not None)
            or (args.project is not None and folder.name.casefold() != 'tools')):
        return _error('invalid_arguments')
    if installed:
        info = project_info(folder.parent, self_check=True)
    elif args.project is not None:
        info = project_info(args.project)
    else:
        info = local_info()
    if args.local or (args.version is None and not args.allow_network) or info['status'] != 'local':
        return info
    return resolve(args.version, local_version=info['version'], allow_network=args.allow_network, fetch=fetch)


def main(argv=None):
    result = check(sys.argv[1:] if argv is None else argv)
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result['status'] in ('release', 'local') else 2


if __name__ == '__main__':
    raise SystemExit(main())
