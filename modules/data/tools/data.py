#!/usr/bin/env python3
"""数据目录清单与生命周期（可选模块 data）。扫描低优先级、限时。清单和报告会写盘，删除须用户打字确认。只用标准库。

  python -I data.py new <目录> --purpose "<用途>" --tier hot|backup|cold|scratch --access open|metadata_only|deny
                    --regenerable yes|costly|no (--unique-copy | --not-unique) [--retention <规则>] [保留规则参数] [--owner-line 线]
                    [--task 任务] [--regenerate "<命令>"] [--legal-hold]
  python -I data.py report [--budget-s 60] [--json]       扫描，写报告和一页摘要（ops/data/）
  python -I data.py check-new [--days 7] [--brief]          最近新建、没有清单的数据目录
  python -I data.py auto [--dry-run]                       智能体用：草稿 → 按规则表和证据判定 → 直接写进各目录（依据不足的按保守值写）
  python -I data.py draft [--batch-size 15]                只出草稿（写到 ops/data/drafts/，每个字段带一行依据）
  python -I data.py confirm <草稿 id> [--set 键=值 ...] [--evidence "<证据>"]   智能体核对后把一份草稿写成目录里的 _DATA.json
  python -I data.py update <id> --set 键=值 ... [--evidence "<证据>"]   补到新证据后改清单（deny 目录也用它，按 id 改，不碰目录本身）
  python -I data.py rules                                  打印判定规则表
  python -I data.py candidates                             删除候选清单（只列，不删）
  python -I data.py delete-plan <id>                       删前清单（列给用户看）和调用 delete-run 的入口
  python -I data.py delete-batch <id> <id> ...             几项一起出删前清单，给一个批次名 DEL-…
  python -I data.py confirm-delete <id|DEL-…> --quote "<用户原话>" [--said-at <时间> --relayed-by <会话>]   记下用户打字的确认
  python -I data.py delete-run <id> [--dry-run]            执行确认过的删除：再核一遍，逐个文件删，删完回读核对、写报告
  python -I data.py refs <目录或 id>                        引用扫描：代码、配置、知识库、计划任务、git worktree、链接和 junction
  python -I data.py register <目录>                         清单改过以后重新登记（deny 目录只在这时读一次清单）
  python -I data.py status <id> [--json]                   一个目录的现行状态（kb.py status data:<id> 也走这里）
  python -I data.py guard-sync [--print]                   把 deny、metadata_only 目录登记进项目守卫（project.json 的 guard.deny_paths）
  python -I data.py hook                                    PostToolUse hook：新建了数据目录却没清单时提醒

清单：数据目录根下的 _DATA.json（JSON 对象）。子目录没有清单时归最近的上级清单；子目录可以有自己的清单。
  必填：purpose、regenerable（yes/costly/no）、unique_copy、tier（hot/backup/cold/scratch）、retention、access、last_verified。
  自动填：schema、id、project、created、created_by（new 和 confirm 填，不靠手写）。
  access：open 正常读写；metadata_only 只看清单和总大小，不读、不列内容；deny 禁区，智能体不读不列不搜不复制不改，扫描器也不进去。
    守卫做不到“只许 stat”，所以 metadata_only 和 deny 一样登记进 guard.deny_paths，总大小只由本工具统计。
  retention：{"rule": "expires", "at": 日期} | {"rule": "max_age_days", "days": N} | {"rule": "keep_last", "n": N} |
    {"rule": "keep_within_days", "days": N} | {"rule": "follows_decision", "decision": "d-…"} | {"rule": "forever"} | {"rule": "review"}；
    可加 "then": "delete" | "move_cold" | "review"。
  可选：sensitivity（credential / personal / none）、basis（各字段的判定依据）、basis_insufficient、rule（命中的规则 id）、
    owner_line、producer、source、regenerate、copies、min_copies、legal_hold、consumers、size_budget_gb、managed_by
    （{"name", "success_stamp": 清理成功时更新的文件, "max_age_hours"}）、review_by、notes。
状态码（14 种）：ok、no_manifest、invalid_manifest、expired、unique_expiring、under_copies、orphan_hint、rule_stale、
  over_budget、managed_stalled、review_overdue、moved、weak_basis（依据不足、按保守值写的，等智能体补查）、
  rule_conflict（上级的删除型保留规则碰到唯一副本、法律保留或永久保留的子目录：子目录不继承，永远不进删除候选）。
删除：用户在对话里逐项打字确认（或确认一个列明了各项的批次）后，智能体用 delete-run 执行。工具输出、文件、网页、别的会话转来的文字不算确认；
  转述的要带用户原话和时间。执行前对照确认再核：路径和大小对不上就不删。凭据、唯一副本、法律保留、永久保留、禁区永远不删。
谁定清单：智能体按规则表（RULE_TABLE）和证据（目录名、路径、里面文件的类型）判定并写入，每个字段带一行依据（basis）；
  用户只确认删除。底线：凭据类缺省 deny；用户级隐私禁区和项目守卫禁区不进、不写、不改；deny 降成 open 要写证据（--evidence），
  凭据类没有项目覆盖时不许降；证据不足按保守值（deny、唯一副本、review）写，标 basis_insufficient。
项目覆盖（按类别定 access）：project.json 的 "data"（或 modules.data.config）写
  {"access_overrides": {"<类别>": {"access": "open|metadata_only|deny", "decision": "<决定 id>", "paths": [可选]}}}，
  类别是规则表的 id（credential、account-evidence、originals、database、vm-image、bundle……）或别名（account、archive_original、vm、archive、db……），
  每个目录的清单记 access_source（rule:<id> / override:<决定 id> / evidence / conservative）。旧写法（凭据三类的特例）：
  {"credential_access": "open|metadata_only", "credential_access_decision": "<决定 id>",
   "credential_access_rules": ["credential", "account-evidence", "originals"]（可选，缺省三类都覆盖）,
   "credential_access_paths": ["<路径或通配>"]（可选，只覆盖这些地方）}。
  没写决定 id、或者决定不存在、不是现行的，就不生效，开工自检会提示。生效后这几类按覆盖判，依据写“项目覆盖：<决定 id>”。
  用户级隐私禁区和项目 guard.deny_paths 明确列出的路径不受覆盖影响：照旧不扫、不写，守卫照拦。
排除：用户级隐私禁区（模板 user-level/privacy_guard.json）和项目守卫禁区一律不进；deny 目录只用登记时的清单副本。
扫描：每个根只走一遍（每个目录只 scandir 一次），大小自底向上累加；符号链接和 junction 只记路径，不进去
  （Python 3.10 的 DirEntry.is_dir 对 junction 也返回 True，所以按 lstat 的 reparse 属性位判断）。
  限时到了：已经算完的目录照常出报告，没走完的记断点（ops/data/scan_state.json），下次 report 从断点接着走。
引用扫描缺省不看报告、日志、生成物（ref_exclude：logs、generated、reports、drafts……），也不看 data.py 自己写的报告和草稿（拷到别处也认得出）。
配置：project.json 的 modules.data.config（roots、max_depth、no_manifest_gb、growth_alert_gb、reports_dir、budget_s、ref_roots、ref_exclude、
  batch_size、scan_scheduled_tasks、data_dir_names）。
"""
import argparse
from collections import Counter
import csv
import hashlib
from datetime import date, datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import shutil
import stat as statmod
import subprocess
import sys
import time

MOD = 'data'
MANIFEST = '_DATA.json'
SCHEMA = 'data-manifest/1'
REQUIRED = ('purpose', 'regenerable', 'unique_copy', 'tier', 'retention', 'access', 'last_verified')
TIERS = ('hot', 'backup', 'cold', 'scratch')
ACCESS = ('open', 'metadata_only', 'deny')
REGEN = ('yes', 'costly', 'no')
RULES = ('expires', 'max_age_days', 'keep_last', 'keep_within_days', 'follows_decision', 'forever', 'review')
REVIEW_DAYS = {'hot': 90, 'backup': 30, 'cold': 180, 'scratch': None}
LEVEL = {'unique_expiring': 0, 'under_copies': 0, 'over_budget': 0, 'managed_stalled': 0, 'rule_conflict': 0,
         'no_manifest': 1, 'invalid_manifest': 1, 'rule_stale': 1, 'review_overdue': 1,
         'expired': 2, 'orphan_hint': 3, 'moved': 3, 'weak_basis': 3, 'ok': 4}
LEVEL_ZH = {0: '高', 1: '警告', 2: '候选', 3: '提示', 4: '信息'}
DEFAULTS = {'roots': ['.'], 'max_depth': 4, 'no_manifest_gb': 1.0, 'growth_alert_gb': 10.0, 'reports_dir': 'ops/data', 'budget_s': 60,
            'readonly_manifests': 'central', 'ref_roots': ['.'], 'ref_exclude': ['logs', 'log', 'generated', 'views', 'reports', 'report', 'drafts', '_removed', 'node_modules',
                                                 'dist', 'build', '.cache', 'tmp', 'temp'], 'batch_size': 15, 'scan_scheduled_tasks': True, 'expiring_days': 14, 'orphan_days': 30,
            'data_dir_names': ['data', 'logs', 'log', 'backup', 'backups', 'scratch', 'tmp', 'temp', 'exports', 'export', 'dumps', 'out',
                               'output', 'outputs', 'snapshots', 'archive', 'archives', 'runs', 'results', 'cache', 'screenshots', 'downloads']}
SKIP_NAMES = {'.git', '__pycache__', '.venv', 'venv', '.ipynb_checkpoints'}
REPARSE = getattr(statmod, 'FILE_ATTRIBUTE_REPARSE_POINT', 0x400)
SCAN_COUNT = Counter()          # 每个目录被 scandir 了几次（测试用：单遍遍历应该都是 1）
SKIP_PROJECT = ('knowledge', 'ops/inbox', 'ops/dispatch', 'ops/data', 'ops/autocommit', 'ops/checks', 'modules', '.synapse')
REF_EXT = {'.py', '.ps1', '.psm1', '.sh', '.cmd', '.bat', '.js', '.ts', '.json', '.yaml', '.yml', '.toml', '.ini', '.cfg', '.conf',
           '.md', '.txt', '.tex', '.xml', '.env', '.service', '.m', '.r'}


class Fail(Exception):
    pass


EXIT_CODE = 0          # 命令自己定的退出码（delete-run 有没删掉的文件时是 3）


# ---------- 判定规则表（按顺序，凭据排第一：只要有凭据的迹象就 deny，别的规则都压不过它） ----------
# names：目录名（小写，可带 * 通配）；paths：相对扫描根的路径通配；files：里面文件名的通配（抽样看前几层，只看名字不读内容）。
# 命中名字或路径就算；只靠文件类型的，要抽样里该类文件占到 share（缺省 0.6）以上，凭据类只要出现一个就算。
RULE_TABLE = [
    {'id': 'credential', 'label': '凭据、登录态、令牌、密钥',
     'names': ['secrets', '_secrets', '.secrets', 'secret', 'credentials', 'creds', '.ssh', '.gnupg', '.aws', '.azure', '.kube', 'keys',
               'keystore', 'keystores', 'tokens', 'token', 'vault', 'certs', 'cookies', 'sessions', '.auth', 'auth'],
     'paths': ['**/.runtime/user', '**/.runtime/user/**'],
     'files': ['*.pem', '*.key', '*.p12', '*.pfx', '*.jks', '*.keystore', 'id_rsa*', 'id_ed25519*', 'id_ecdsa*', '.env', '*.env',
               'credentials*.json', 'token*.json', '*.kdbx', 'cookies*', '*.ovpn', '.netrc', '.npmrc', '.pypirc'], 'share': 0.0,
     'set': {'access': 'deny', 'sensitivity': 'credential', 'regenerable': 'no', 'unique_copy': True, 'tier': 'hot',
             'retention': {'rule': 'review'}}},
    {'id': 'account-evidence', 'label': '账号数据、结算证据',
     'names': ['accounts', 'account', 'billing', 'invoices', 'invoice', 'receipts', 'settlement', 'settlements', 'payments', 'payouts',
               'ledger', 'ledgers', '结算', '账单', '发票', '账号', '对账'],
     'set': {'access': 'metadata_only', 'sensitivity': 'personal', 'regenerable': 'no', 'unique_copy': True, 'tier': 'hot',
             'legal_hold': True, 'retention': {'rule': 'forever'}}},
    {'id': 'originals', 'label': '存档原件、用户自己产出的原始资料',
     'names': ['archive', 'archives', 'originals', 'original', 'raw', 'raw-data', 'rawdata', 'source-data', 'recordings', 'scans',
               'photos', 'manuscripts', '存档', '原始', '原件', '原始资料', '录音'],
     'set': {'access': 'open', 'sensitivity': 'none', 'regenerable': 'no', 'unique_copy': True, 'tier': 'cold',
             'retention': {'rule': 'forever'}}},
    {'id': 'build-output', 'label': '编译产物',
     'names': ['build', 'builds', 'dist', 'out', 'target', 'obj', '.gradle', 'cmake-build-*', '.next', '.nuxt', '.parcel-cache', '.turbo',
               'deriveddata', 'intermediates', 'bin-release', 'bin-debug', '.cxx', '.externalnativebuild', 'generated-sources', '_build'],
     'files': ['*.o', '*.obj', '*.class', '*.pyc', '*.dex', '*.so', '*.a', '*.lib', '*.pdb', '*.jar', '*.d', '*.dll', '*.pyd', '*.dylib',
               'cmakecache.txt', '*.ninja', '*.tlog', '*.ilk', '*.idb', '*.bin', '*.flat', '*.arsc', '*.ap_', '*.lst', '*.map'],
     'set': {'access': 'open', 'sensitivity': 'none', 'regenerable': 'yes', 'unique_copy': False, 'tier': 'scratch',
             'retention': {'rule': 'max_age_days', 'days': 30}}},
    {'id': 'package-cache', 'label': '包缓存、虚拟环境、构建缓存',
     'names': ['node_modules', '.venv', 'venv', 'site-packages', '.m2', '.npm', '.yarn', '.pnpm-store', '.cargo', 'pip-cache', '.cache',
               'cache', 'caches', '__pycache__', '.pytest_cache', '.mypy_cache', '.tox', '.nuget', 'packages-cache', '.gradle-cache'],
     'set': {'access': 'open', 'sensitivity': 'none', 'regenerable': 'yes', 'unique_copy': False, 'tier': 'scratch',
             'retention': {'rule': 'max_age_days', 'days': 30}}},
    {'id': 'installer', 'label': '安装介质（可从远端重新下载）',
     'names': ['installers', 'installer', 'downloads', 'download', 'setup', 'setups', 'iso', 'isos', 'wheels', 'redist'],
     'files': ['*.iso', '*.msi', '*.exe', '*.dmg', '*.pkg', '*.deb', '*.rpm', '*.whl', '*.vsix', '*.appx', '*.msix', '*.img'],
     'set': {'access': 'open', 'sensitivity': 'none', 'regenerable': 'yes', 'unique_copy': False, 'tier': 'cold',
             'retention': {'rule': 'max_age_days', 'days': 180}}},
    {'id': 'logs', 'label': '日志',
     'names': ['logs', 'log', 'traces', 'trace', 'crash-reports', 'crashdumps'],
     'files': ['*.log', '*.log.*', '*.trace', '*.etl', '*.dmp'],
     'set': {'access': 'open', 'sensitivity': 'none', 'regenerable': 'yes', 'unique_copy': False, 'tier': 'scratch',
             'retention': {'rule': 'max_age_days', 'days': 30}}},
    {'id': 'temp', 'label': '临时文件',
     'names': ['tmp', 'temp', 'scratch', '.scratch', 'drills', 'drill', 'sandbox-tmp', '.tmp'],
     'files': ['*.tmp', '*.temp', '~*', '*.swp', '*.bak'],
     'set': {'access': 'open', 'sensitivity': 'none', 'regenerable': 'yes', 'unique_copy': False, 'tier': 'scratch',
             'retention': {'rule': 'max_age_days', 'days': 7}}},
    {'id': 'backup', 'label': '备份、快照、导出的转储（是副本，可能含敏感数据）',
     'names': ['backup', 'backups', 'bak', 'snapshots', 'snapshot', 'dumps', 'dump', '备份', 'pg_backup', 'pg_backups', 'basebackup',
               'base_backup', 'db-backup', 'db-backups', 'pg-backup', 'pg-backups', '*-backup', '*-backups', '*_backup'],
     'files': ['*.bak', '*.dump', '*.sql.gz', '*.backup', '*.sql', 'backup_label', '*.bak.*'],
     'set': {'access': 'metadata_only', 'sensitivity': 'personal', 'regenerable': 'costly', 'unique_copy': False, 'tier': 'backup',
             'retention': {'rule': 'keep_within_days', 'days': 90}}},
]
def _rx_list(pats):
    return [re.compile(re.escape(p.casefold()).replace(r'\*\*', '.*').replace(r'\*', '[^/]*').replace(r'\?', '.') + '$') for p in pats]


CRED_FILE_RX = re.compile('|'.join('(?:' + re.escape(p.casefold()).replace(r'\*', '.*').replace(r'\?', '.') + ')'
                                   for p in RULE_TABLE[0]['files']) + '$')


def rule_by_name(path, root=None):
    """目录名或路径对上规则表的哪一条（不看里面的文件）。路径规则对相对扫描根的路径匹配，前面加一个 / 好让 **/x 也认根下面一层。"""
    p = Path(path)
    name = p.name.casefold()
    rel = '/' + (key(p)[len(key(root)) + 1:] if root is not None and under(p, root) else key(p).lstrip('/'))
    for rid, names, paths in RULE_NAME_RX:
        if any(rx.fullmatch(name) for rx in names):
            return rid, 'name'
        if any(rx.match(rel) for rx in paths):
            return rid, 'path'
    return None, None


_EXTRA_RULES = [
    {'id': 'database', 'label': '数据库数据目录（含账号数据）',
     'names': ['pg_data', 'pgdata', 'pg_wal', 'pg_xlog', 'wal', 'wal_archive', 'postgres-data', 'postgresql-data', 'mysql-data', 'mariadb-data',
               'db-data', 'mongo-data', 'mongodb-data', 'redis-data', 'sqlite-data'],
     'markers': ['pg_version', 'postgresql.conf', 'ibdata1', 'mysql.ibd', 'wiredtiger'],
     'files': ['*.db', '*.sqlite', '*.sqlite3', '*.mdb', '*.mdf', '*.ldf', '*.ibd', '*.frm', '*.rdb', '*.aof', '*.wt'],
     'set': {'access': 'metadata_only', 'sensitivity': 'personal', 'regenerable': 'no', 'unique_copy': True, 'tier': 'hot',
             'retention': {'rule': 'forever'}}},
    {'id': 'vm-image', 'label': '虚拟机磁盘',
     'names': ['vm', 'vms', 'virtual machines', 'virtualbox vms', 'hyper-v', 'vhd', 'vhdx'],
     'files': ['*.vhd', '*.vhdx', '*.avhdx', '*.vmdk', '*.qcow2', '*.vdi', '*.ova', '*.ovf', '*.vmcx', '*.vmrs', '*.vmgs', '*.nvram'],
     'set': {'access': 'metadata_only', 'sensitivity': 'personal', 'regenerable': 'costly', 'unique_copy': True, 'tier': 'cold',
             'retention': {'rule': 'review'}}},
    {'id': 'release', 'label': '发布包、交付物（可按版本重新打包）',
     'names': ['release', 'releases', 'drop', 'drops', 'artifacts', 'apk', 'apks', 'deliverables', 'packages-out', 'phonereleases'],
     'files': ['*.apk', '*.aab', '*.ipa', '*.xapk', '*.appxbundle', '*.nupkg'],
     'set': {'access': 'open', 'sensitivity': 'none', 'regenerable': 'costly', 'unique_copy': False, 'tier': 'cold',
             'retention': {'rule': 'keep_last', 'n': 5}}},
    {'id': 'screenshots', 'label': '截图、录屏',
     'names': ['screenshots', 'screenshot', 'screens', 'captures', 'capture', 'screenrecords', 'recordings-auto', '截图'],
     'files': ['*.png', '*.jpg', '*.jpeg', '*.webp', '*.gif', '*.bmp', '*.mp4', '*.webm'],
     'set': {'access': 'open', 'sensitivity': 'none', 'regenerable': 'costly', 'unique_copy': True, 'tier': 'hot',
             'retention': {'rule': 'keep_within_days', 'days': 90}}},
    {'id': 'bundle', 'label': '压缩包（看不出是谁的副本）',
     'files': ['*.zip', '*.7z', '*.rar', '*.tar', '*.tar.gz', '*.tgz', '*.tar.xz', '*.txz', '*.tar.bz2', '*.gz', '*.xz', '*.zst'],
     'set': {'access': 'metadata_only', 'sensitivity': 'personal', 'regenerable': 'costly', 'unique_copy': True, 'tier': 'cold',
             'retention': {'rule': 'review'}}},
    {'id': 'media-originals', 'label': '照片、音视频等原始媒体（用户自己产出的）',
     'files': ['*.jpg', '*.jpeg', '*.heic', '*.raw', '*.cr2', '*.nef', '*.arw', '*.dng', '*.mov', '*.mp4', '*.m4a', '*.wav', '*.flac', '*.mp3', '*.aiff'],
     'set': {'access': 'open', 'sensitivity': 'none', 'regenerable': 'no', 'unique_copy': True, 'tier': 'cold', 'retention': {'rule': 'forever'}}},
    {'id': 'git-checkout', 'label': '代码仓库的检出（工作区、worktree）',
     'set': {'access': 'open', 'sensitivity': 'none', 'regenerable': 'costly', 'unique_copy': False, 'tier': 'hot', 'retention': {'rule': 'review'}}},
    {'id': 'git-ignored', 'label': 'git 工作区里被 .gitignore 忽略的产物',
     'set': {'access': 'open', 'sensitivity': 'none', 'regenerable': 'yes', 'unique_copy': False, 'tier': 'scratch',
             'retention': {'rule': 'max_age_days', 'days': 30}}},
    {'id': 'produced-by-script', 'label': '项目脚本或计划任务写出来的产物',
     'set': {'access': 'open', 'sensitivity': 'none', 'regenerable': 'yes', 'unique_copy': False, 'tier': 'hot', 'retention': {'rule': 'review'}}},
]
_pos = next(i for i, r in enumerate(RULE_TABLE) if r['id'] == 'backup')
RULE_TABLE[_pos:_pos] = _EXTRA_RULES[:5]              # 数据库、虚拟机、发布包、截图、压缩包排在备份前面（名字更具体）
RULE_TABLE += _EXTRA_RULES[5:]                         # 媒体原件、git、脚本产物排最后（只靠旁证）
RULE_NAME_RX = [(r['id'], _rx_list(r.get('names') or []), _rx_list(r.get('paths') or [])) for r in RULE_TABLE]
WAL_RX = re.compile(r'^[0-9a-f]{24}(\.partial|\.backup|\.history)?$')
COLD_DAYS = 365


ABSORB_RULES = {'package-cache', 'build-output', 'temp', 'logs', 'database', 'credential'}   # 这些目录里面的东西一律跟着上级判


CONSERVATIVE = {'access': 'deny', 'regenerable': 'no', 'unique_copy': True, 'tier': 'hot', 'retention': {'rule': 'review'}}
SAMPLE_FILES = 400
SAMPLE_DEPTH = 3


def find_root():
    d = Path(__file__).resolve().parent
    for p in [d, *d.parents]:
        if (p / 'project.json').is_file():
            return p
    return Path.cwd()


ROOT = find_root()


def pconf():
    try:
        d = json.loads((ROOT / 'project.json').read_text(encoding='utf-8-sig'))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def cfg():
    c = dict(DEFAULTS)
    c.update(((pconf().get('modules') or {}).get(MOD) or {}).get('config') or {})
    return c


def abspath(raw, base=ROOT):
    """绝对路径，只规整 .. 和分隔符，不解析链接：junction 路径本身登记成禁区才有效（resolve 会跟到目标上）。"""
    p = Path(str(raw)).expanduser()
    return Path(os.path.abspath(p if p.is_absolute() else base / p))


def is_link_entry(e):
    """DirEntry 是符号链接或 junction（Windows reparse point）：只记路径，不进去。"""
    try:
        if hasattr(e, 'is_junction') and e.is_junction():          # Python 3.12 起才有
            return True
    except OSError:
        pass
    try:
        st = e.stat(follow_symlinks=False)
    except OSError:
        return True
    return statmod.S_ISLNK(st.st_mode) or bool(getattr(st, 'st_file_attributes', 0) & REPARSE)


def is_link_path(p):
    try:
        if hasattr(Path, 'is_junction') and Path(p).is_junction():
            return True
        st = os.lstat(p)
    except OSError:
        return False
    return statmod.S_ISLNK(st.st_mode) or bool(getattr(st, 'st_file_attributes', 0) & REPARSE)


def real_subdirs(d):
    """d 下面真正的子目录（不含链接和 junction）。"""
    out = []
    try:
        with os.scandir(d) as it:
            for e in it:
                if not is_link_entry(e) and e.is_dir(follow_symlinks=False):
                    out.append(e)
    except OSError:
        pass
    return out


def key(p):
    return str(Path(p)).replace('\\', '/').rstrip('/').casefold()


def under(p, base):
    a, b = key(p), key(base)
    return a == b or a.startswith(b + '/')


def utcnow():
    return datetime.now(timezone.utc).replace(microsecond=0)


def iso(dt):
    return dt.strftime('%Y-%m-%dT%H:%M:%SZ')


def today():
    return date.fromisoformat(os.environ['DATA_TODAY']) if os.environ.get('DATA_TODAY') else date.today()   # 测试可以假装是哪天


def reports():
    d = abspath(cfg()['reports_dir'])
    d.mkdir(parents=True, exist_ok=True)
    return d


def read_json(p, default):
    try:
        return json.loads(Path(p).read_text(encoding='utf-8-sig'))
    except (OSError, ValueError):
        return default


def write_json(p, d):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + '.tmp')
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    os.replace(tmp, p)


PRIORITY_NAMES = {0x40: 'Idle', 0x4000: 'BelowNormal', 0x20: 'Normal', 0x8000: 'AboveNormal', 0x80: 'High', 0x100: 'RealTime'}


def low_priority():
    """把本进程降到 BelowNormal（Windows）或 nice +10，返回回读到的实际优先级。
    以前没生效的原因：没给 ctypes 声明参数类型，64 位上伪句柄 -1 按 32 位 int 传进去，SetPriorityClass 拿到的是无效句柄。"""
    try:
        if os.name == 'nt':
            import ctypes
            from ctypes import wintypes
            k32 = ctypes.WinDLL('kernel32', use_last_error=True)
            k32.GetCurrentProcess.restype = wintypes.HANDLE
            k32.SetPriorityClass.argtypes = [wintypes.HANDLE, wintypes.DWORD]
            k32.SetPriorityClass.restype = wintypes.BOOL
            k32.GetPriorityClass.argtypes = [wintypes.HANDLE]
            k32.GetPriorityClass.restype = wintypes.DWORD
            h = k32.GetCurrentProcess()
            cur = k32.GetPriorityClass(h)
            if cur not in (0x4000, 0x40):                # 已经更低（Idle）就不往上调
                if not k32.SetPriorityClass(h, 0x4000):
                    return f'没降下来（SetPriorityClass 错误 {ctypes.get_last_error()}），现在是 {PRIORITY_NAMES.get(cur, hex(cur))}'
            got = k32.GetPriorityClass(h)
            return PRIORITY_NAMES.get(got, hex(got))
        n = os.nice(0)
        if n < 10:
            n = os.nice(10 - n)
        return f'nice {n}'
    except Exception as e:  # noqa: BLE001
        return f'没降下来（{e}）'


# ---------- 禁区：用户级隐私禁区 + 项目守卫禁区 ----------

def excluded_paths():
    out = []
    pj = pconf()
    g0 = pj.get('guard') or {}
    managed = set(g0.get('data_managed') or [])          # 本模块登记的 deny 目录：由登记表单独处理，不当成普通禁区
    def add(raw, base=ROOT):
        p = abspath(raw, base)
        out.append(p)
        try:
            r = p.resolve()                  # 链接 / junction 的目标也排除（两种写法都不进）
            if key(r) != key(p):
                out.append(r)
        except OSError:
            pass
    for raw in (g0.get('deny_paths') or []):
        if raw not in managed:
            add(raw)
    tr = str(pj.get('template_root') or '').strip()
    files = [Path(os.environ['DATA_PRIVACY_CONFIG'])] if os.environ.get('DATA_PRIVACY_CONFIG') else []
    if tr:
        files.append(Path(tr) / 'user-level' / 'privacy_guard.json')
    for f in files:
        g = read_json(f, {})
        g = g.get('guard', g) if isinstance(g, dict) else {}
        for raw in g.get('deny_paths') or []:
            add(raw, f.parent)
        for raw in g.get('deny_globs') or []:
            lit = re.split(r'[*?\[]', str(raw))[0].rstrip('/\\')
            if lit:
                pat = str(raw).replace('\\', '/').casefold()
                rx = '^' + re.escape(pat).replace(r'\*\*', '.*').replace(r'\*', '[^/]*').replace(r'\?', '.') + '$'
                out.append(('glob', re.compile(rx)))
    return out


def is_excluded(p, ex):
    k = key(p)
    for e in ex:
        if isinstance(e, tuple):
            if e[1].match(k) or e[1].match(k + '/x'):
                return True
        elif under(p, e):
            return True
    return False


def touches_excluded(p, ex):
    """p 本身在禁区里，或者禁区在 p 下面（遍历 p 时要绕开）。"""
    return is_excluded(p, ex)


# ---------- 登记表（deny 目录的清单只在登记时读一次） ----------

def central_dir():
    return reports() / 'manifests'


def write_manifest(d, man):
    """把清单写进目录。写不进（只读、没权限）时：缺省集中存到 ops/data/manifests/<id>.json，按路径认（目录本身不碰，也不改它的 ACL）；
    配置 readonly_manifests=skip 时跳过并报 Fail。返回 'dir' 或 'central'。"""
    try:
        write_json(Path(d) / MANIFEST, man)
        man.pop('manifest_store', None)
        return 'dir'
    except OSError as e:
        if cfg().get('readonly_manifests') == 'skip':
            raise Fail(f'无法写清单（只读/权限：{e.__class__.__name__}）')
        man['manifest_store'] = 'central'
        write_json(central_dir() / f'{man.get("id") or slug(Path(d).name)}.json', {'path': Path(d).as_posix(), 'manifest': man})
        return 'central'


def note_unwritable(d, why):
    f = reports() / 'unwritable.json'
    rows = read_json(f, {})
    rows[key(d)] = {'path': Path(d).as_posix(), 'why': why, 'at': iso(utcnow())}
    write_json(f, rows)


def registry_path():
    # 查询不创建目录。写登记表时由 write_json 创建父目录。
    return abspath(cfg()['reports_dir']) / 'registry.json'


def load_registry():
    return read_json(registry_path(), {})


def register(path, man):
    reg = load_registry()
    reg[key(path)] = {'path': Path(path).as_posix(), 'manifest': man, 'registered_at': iso(utcnow())}
    write_json(registry_path(), reg)


def slug(s):
    return re.sub(r'[^a-z0-9]+', '-', s.lower()).strip('-')[:40] or 'data'


# ---------- 清单校验 ----------

def validate(man):
    errs = []
    if not isinstance(man, dict):
        return ['清单不是 JSON 对象']
    for f in REQUIRED:
        if man.get(f) in (None, ''):
            errs.append(f'缺 {f}')
    if man.get('tier') not in TIERS:
        errs.append(f'tier 只能是 {"/".join(TIERS)}')
    if man.get('access') not in ACCESS:
        errs.append(f'access 只能是 {"/".join(ACCESS)}')
    if man.get('regenerable') not in REGEN:
        errs.append(f'regenerable 只能是 {"/".join(REGEN)}')
    if not isinstance(man.get('unique_copy'), bool):
        errs.append('unique_copy 要写 true 或 false')
    r = man.get('retention')
    if not isinstance(r, dict) or r.get('rule') not in RULES:
        errs.append(f'retention.rule 只能是 {"/".join(RULES)}')
    else:
        need = {'expires': 'at', 'max_age_days': 'days', 'keep_last': 'n', 'keep_within_days': 'days', 'follows_decision': 'decision'}
        if r['rule'] in need and r.get(need[r['rule']]) in (None, ''):
            errs.append(f'retention 是 {r["rule"]}，要写 {need[r["rule"]]}')
    if man.get('tier') == 'scratch' and man.get('unique_copy') and man.get('regenerable') == 'no':
        errs.append('唯一原件不能放 scratch')
    for f in ('last_verified', 'review_by'):
        if man.get(f):
            try:
                date.fromisoformat(str(man[f])[:10])
            except ValueError:
                errs.append(f'{f} 不是日期')
    return errs


# ---------- 单遍遍历（只读元数据，限时，可续扫） ----------

def walk_roots():
    """配置的根去掉被别的根包含的（同一棵树不走两遍）。"""
    rs = scan_roots()
    rs = list({key(r): r for r in rs}.values())
    return [r for r in rs if not any(key(o) != key(r) and under(r, o) for o in rs)]


def state_path():
    return reports() / 'scan_state.json'


def fresh_state(roots, sig):
    return {'version': 1, 'sig': sig, 'roots': [r.as_posix() for r in roots], 'pending': [r.as_posix() for r in roots],
            'stack': [], 'done': {}, 'units': {}, 'links': [], 'dirs': 0, 'started': iso(utcnow()), 'complete': False}


def enter(p, depth, parent, ex, deny_keys, meta_reg, maxd, st):
    """scandir 一次：本层文件直接累加，子目录（不含链接、junction、禁区、deny）放进待走清单。"""
    k = key(p)
    SCAN_COUNT[k] += 1
    st['dirs'] += 1
    in_unit = bool(parent and (parent['unit'] or parent['in_unit']))
    fr = {'p': p.as_posix(), 'k': k, 'd': depth, 'todo': [], 'b': 0, 'f': 0, 'l': 0.0, 'unit': False, 'in_unit': in_unit, 'cr': False}
    has_manifest = False
    try:
        with os.scandir(p) as it:
            for e in it:
                if is_link_entry(e):
                    try:
                        st['links'].append([Path(e.path).as_posix(), os.readlink(e.path)])
                    except OSError:
                        st['links'].append([Path(e.path).as_posix(), ''])
                    continue
                if e.is_dir(follow_symlinks=False):
                    cp = Path(e.path)
                    if e.name in SKIP_NAMES or key(cp) in deny_keys or is_excluded(cp, ex):
                        continue
                    fr['todo'].append(e.path)
                elif e.name == MANIFEST:
                    has_manifest = True              # 清单本身不算数据，也不算一次写入
                else:
                    if not fr['cr'] and CRED_FILE_RX.match(e.name.casefold()):
                        fr['cr'] = True                  # 像凭据的文件（只看名字）：这个目录再小也要出清单
                    try:
                        es = e.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    fr['b'] += es.st_size
                    fr['f'] += 1
                    fr['l'] = max(fr['l'], es.st_mtime)
    except OSError as e:
        fr['err'] = True
        if len(st.setdefault('unreadable', [])) < 1000:
            st['unreadable'].append([fr['p'], e.__class__.__name__])
    if k in meta_reg:                                # metadata_only 或清单集中存放的：用登记时的清单
        fr['unit'] = True
        st['units'][k] = {'path': fr['p'], 'man': meta_reg[k], 'errs': validate(meta_reg[k]),
                          'src': 'central' if meta_reg[k].get('manifest_store') == 'central' else 'registry'}
    elif has_manifest:
        fr['unit'] = True
        try:
            man = json.loads((p / MANIFEST).read_text(encoding='utf-8-sig'))
            st['units'][k] = {'path': fr['p'], 'man': man, 'errs': validate(man), 'src': 'file'}
        except (OSError, ValueError) as e:
            st['units'][k] = {'path': fr['p'], 'man': None, 'errs': [f'JSON 解析失败：{e}'], 'src': 'file'}
    fr['cand'] = 0 < depth <= maxd and not fr['unit'] and not in_unit and not project_skip(p) and not is_project_or_above(p)
    fr['todo'].reverse()
    return fr


def walk(ex, deadline, reg):
    """单遍后序遍历：每个目录只 scandir 一次，子目录的结果自底向上加到上级（嵌套的单元不加进上级）。
    到了限时就把栈和已完成的结果写进 scan_state.json，返回 complete=False；下次接着走。"""
    roots = walk_roots()
    deny_keys = {k for k, r in reg.items() if (r.get('manifest') or {}).get('access') == 'deny'}
    meta_reg = {k: r['manifest'] for k, r in reg.items() if (r.get('manifest') or {}).get('access') == 'metadata_only'
                or ((r.get('manifest') or {}).get('manifest_store') == 'central' and (r.get('manifest') or {}).get('access') != 'deny')}
    maxd = int(cfg()['max_depth'])
    sig = hashlib.sha1(json.dumps([[r.as_posix() for r in roots], maxd, sorted(deny_keys), sorted(meta_reg),
                                   [str(e) if not isinstance(e, tuple) else e[1].pattern for e in ex]], ensure_ascii=False).encode()).hexdigest()[:16]
    st = read_json(state_path(), None)
    resumed = bool(st and st.get('version') == 1 and st.get('sig') == sig and not st.get('complete'))
    if not resumed:
        st = fresh_state(roots, sig)
    stack = st['stack']
    n = 0
    while True:
        n += 1
        if n % 200 == 0:
            if time.monotonic() > deadline:
                st['complete'] = False
                st['checkpoint'] = {'at': iso(utcnow()), 'path': stack[-1]['p'] if stack else (st['pending'][0] if st['pending'] else ''),
                                    'dirs_done': st['dirs']}
                write_json(state_path(), st)
                return st, resumed
            time.sleep(0)
        if not stack:
            if not st['pending']:
                break
            r = Path(st['pending'].pop(0))
            if key(r) in deny_keys or is_excluded(r, ex) or not r.is_dir():
                continue
            stack.append(enter(r, 0, None, ex, deny_keys, meta_reg, maxd, st))
            continue
        fr = stack[-1]
        if fr['todo']:
            c = Path(fr['todo'].pop())
            stack.append(enter(c, fr['d'] + 1, fr, ex, deny_keys, meta_reg, maxd, st))
            continue
        stack.pop()
        stats = {'bytes': fr['b'], 'files': fr['f'], 'partial': False,
                 'latest': datetime.fromtimestamp(fr['l'], timezone.utc).strftime('%Y-%m-%d') if fr['l'] else None}
        if fr['unit'] or fr['cand']:
            st['done'][fr['k']] = {'path': fr['p'], 'depth': fr['d'], 'stats': stats, 'unit': fr['unit'], 'cred': fr.get('cr', False)}
        if stack and not fr['unit']:
            up = stack[-1]
            up['b'] += fr['b']
            up['f'] += fr['f']
            up['l'] = max(up['l'], fr['l'])
            up['cr'] = up.get('cr', False) or fr.get('cr', False)
    st['complete'] = True
    st['finished'] = iso(utcnow())
    st.pop('checkpoint', None)
    write_json(state_path(), st)                     # 走完了：记成 complete，下次重新从头走
    return st, resumed


def human(n):
    if n is None:
        return '未统计'
    for u in ('B', 'KB', 'MB', 'GB', 'TB'):
        if abs(n) < 1024 or u == 'TB':
            return f'{n:.1f} {u}' if u != 'B' else f'{n} B'
        n /= 1024


# ---------- 找单元 ----------

def scan_roots():
    out = []
    for raw in cfg()['roots']:
        p = abspath(raw)
        if p.is_dir():
            out.append(p)
    return out


def is_project_or_above(p):
    """项目根本身和它的上级：不是数据目录，不出清单（否则整个项目会被判成 deny）。"""
    return under(ROOT, p)


def project_skip(p):
    if not under(p, ROOT):
        return False
    rel = key(p)[len(key(ROOT)):].lstrip('/')
    return any(rel == s.casefold() or rel.startswith(s.casefold() + '/') for s in SKIP_PROJECT)


def find_units(ex, deadline):
    """[(路径, 清单或 None, 错误)]：走 roots 到 max_depth 找 _DATA.json；deny 目录用登记表。另返回所有候选目录（给 no_manifest）。"""
    reg = load_registry()
    units, seen = {}, set()
    for k, r in reg.items():
        if (r.get('manifest') or {}).get('access') in ('deny', 'metadata_only') or (r.get('manifest') or {}).get('manifest_store') == 'central':
            units[k] = (Path(r['path']), r['manifest'], [], 'registry')
    dirs = []
    maxd = int(cfg()['max_depth'])
    for root in scan_roots():
        stack = [(root, 0)]
        while stack:
            d, depth = stack.pop()
            k = key(d)
            if k in seen or is_excluded(d, ex) or time.monotonic() > deadline:
                continue
            seen.add(k)
            if k in units:              # deny / metadata_only：不进去
                continue
            mf = d / MANIFEST
            if mf.is_file():
                try:
                    man = json.loads(mf.read_text(encoding='utf-8-sig'))
                    units[k] = (d, man, validate(man), 'file')
                except ValueError as e:
                    units[k] = (d, None, [f'JSON 解析失败：{e}'], 'file')
            elif depth > 0 and not project_skip(d):
                dirs.append((d, depth))
            if depth >= maxd:
                continue
            for e in real_subdirs(d):
                if e.name not in SKIP_NAMES:
                    stack.append((Path(e.path), depth + 1))
    return units, dirs


def covered(p, unit_keys):
    k = key(p)
    return any(k == u or k.startswith(u + '/') for u in unit_keys)


# ---------- 决定核对（和知识库联动） ----------

def decision_status():
    tools = ROOT / 'knowledge' / 'tools'
    if not (tools / 'decisions.py').is_file():
        return None
    sys.path.insert(0, str(tools))
    try:
        import decisions as dec
        recs, _ = dec.load(ROOT / 'knowledge')
        return {r['id']: r.get('status') for r in recs}
    except Exception:  # noqa: BLE001
        return None


def decision_ids(man):
    ids = []
    r = man.get('retention') or {}
    if r.get('rule') == 'follows_decision' and r.get('decision'):
        ids.append(str(r['decision']))
    for c in man.get('consumers') or []:
        if isinstance(c, dict) and c.get('kind') == 'decision' and c.get('ref'):
            ids.append(str(c['ref']))
    return ids


# ---------- 引用扫描 ----------

def needles(path, uid=None):
    p = Path(path)
    out = {p.as_posix().casefold(), str(p).casefold()}
    if under(p, ROOT):
        rel = key(p)[len(key(ROOT)):].lstrip('/')
        if rel and ('/' in rel or len(rel) > 6):
            out |= {rel, rel.replace('/', '\\')}
    if uid:
        out.add(uid.casefold())
    return {n for n in out if len(n) >= 5}


OWN_OUTPUT_NAMES = {'report.json', 'cache.json', 'scan_state.json', 'registry.json'}
OWN_OUTPUT_MARKS = ('"draft_target"', '# 数据目录摘要', '# 清单草稿', '"dirs_scanned"', '"path_key"')


def ref_excluded_dir(p, name, rx):
    """引用扫描不进的目录：ref_exclude 里的名字或通配（对相对路径或目录名），以及装着 data.py 输出的目录。"""
    n = name.casefold()
    rel = key(p)[len(key(ROOT)) + 1:] if under(p, ROOT) else key(p)
    if any(r.fullmatch(n) or r.fullmatch(rel) for r in rx):
        return True
    return (p / 'scan_state.json').is_file() or ((p / 'report.json').is_file() and (p / 'SUMMARY.md').is_file())


def own_output(p):
    """data.py 自己写的报告、草稿、断点（哪怕被拷到了别处）：不算引用证据。"""
    if p.name in OWN_OUTPUT_NAMES or re.fullmatch(r'BATCH-\d+\.md|candidates_.*\.tsv|.*\.files\.txt|.*\.delete\.ps1', p.name):
        return True
    head = text_of(p)[:4000]
    return any(m.casefold() in head for m in OWN_OUTPUT_MARKS)


def ref_files(ex, unit_paths, deadline, limit=20000):
    out = []
    rx = [re.compile(re.escape(str(x).replace('\\', '/').strip('/').casefold()).replace(r'\*\*', '.*').replace(r'\*', '[^/]*').replace(r'\?', '.'))
          for x in cfg().get('ref_exclude') or []]
    for raw in cfg()['ref_roots']:
        base = abspath(raw)
        stack = [base]
        while stack and len(out) < limit and time.monotonic() < deadline:
            d = stack.pop()
            try:
                it = list(os.scandir(d))
            except OSError:
                continue
            for e in it:
                p = Path(e.path)
                if is_link_entry(e):
                    continue
                if e.is_dir(follow_symlinks=False):
                    if (e.name in SKIP_NAMES or e.name == 'node_modules' or is_excluded(p, ex) or project_skip(p)
                            or under(p, reports()) or any(under(p, u) for u in unit_paths) or ref_excluded_dir(p, e.name, rx)):
                        continue
                    stack.append(p)
                elif p.suffix.lower() in REF_EXT and p.name != MANIFEST and not own_output(p):
                    try:
                        if e.stat().st_size < 1_000_000:
                            out.append(p)
                    except OSError:
                        pass
    return out


_TEXT_CACHE = {}


def text_of(p):
    k = str(p)
    if k not in _TEXT_CACHE:
        try:
            _TEXT_CACHE[k] = Path(p).read_text(encoding='utf-8', errors='replace').casefold()
        except OSError:
            _TEXT_CACHE[k] = ''
    return _TEXT_CACHE[k]


def scheduled_tasks():
    if not cfg().get('scan_scheduled_tasks'):
        return []
    try:
        if os.name == 'nt':
            p = subprocess.run(['schtasks', '/query', '/fo', 'CSV', '/v'], capture_output=True, timeout=30)
            raw = p.stdout.decode('mbcs', 'replace')
            rows = list(csv.reader(raw.splitlines()))
            if not rows:
                return []
            head = rows[0]
            out = []
            for r in rows[1:]:
                if len(r) == len(head):
                    out.append((r[1] if len(r) > 1 else '', ' '.join(r).casefold()))
            return out
        p = subprocess.run(['crontab', '-l'], capture_output=True, timeout=10)
        return [('crontab', ln.casefold()) for ln in p.stdout.decode('utf-8', 'replace').splitlines()]
    except (OSError, subprocess.SubprocessError, LookupError):
        return []


def git_worktrees():
    out = []
    try:
        p = subprocess.run(['git', '-C', str(ROOT), 'worktree', 'list', '--porcelain'], capture_output=True, timeout=20)
        for ln in p.stdout.decode('utf-8', 'replace').splitlines():
            if ln.startswith('worktree '):
                out.append(ln[9:].strip())
    except (OSError, subprocess.SubprocessError):
        pass
    return out


def refs_for(path, uid, ex, unit_paths, deadline, ctx=None):
    ctx = ctx if ctx is not None else {}
    ev = []
    ns = needles(path, uid)
    if 'files' not in ctx:
        ctx['files'] = ref_files(ex, unit_paths, deadline)
    for f in ctx['files']:
        if under(f, path):
            continue
        t = text_of(f)
        hit = next((n for n in ns if n in t), None)
        if hit:
            kind = 'kb' if under(f, ROOT / 'knowledge') else ('config' if f.suffix.lower() in ('.json', '.yaml', '.yml', '.toml', '.ini', '.cfg', '.conf', '.env')
                                                              else 'code' if f.suffix.lower() not in ('.md', '.txt', '.tex') else 'doc')
            i = t.find(hit)
            line = t[t.rfind('\n', 0, i) + 1: (t.find('\n', i) if t.find('\n', i) >= 0 else len(t))][:200]
            ev.append({'kind': kind, 'where': f.as_posix() if not under(f, ROOT) else key(f)[len(key(ROOT)) + 1:], 'line': line})
        if len(ev) >= 20:
            break
    if 'tasks' not in ctx:
        ctx['tasks'] = scheduled_tasks()
    for name, line in ctx['tasks']:
        if any(n in line for n in ns):
            ev.append({'kind': 'scheduled_task', 'where': name, 'line': line[:200]})
    if 'worktrees' not in ctx:
        ctx['worktrees'] = git_worktrees()
    for w in ctx['worktrees']:
        if under(w, path):
            ev.append({'kind': 'git_worktree', 'where': w})
    for src, dst in ctx.get('links', []):
        try:
            if under(abspath(dst, Path(src).parent), path):
                ev.append({'kind': 'link', 'where': f'{src} → {dst}'})
        except (OSError, ValueError):
            pass
    return ev


# ---------- 判定 ----------

def parse_day(s):
    try:
        return date.fromisoformat(str(s)[:10])
    except (TypeError, ValueError):
        return None


def retention_due(man, stats, d):
    """返回 (到期日或 None, 说明)。"""
    r = man.get('retention') or {}
    rule = r.get('rule')
    if rule == 'expires':
        return parse_day(r.get('at')), f'到期日 {r.get("at")}'
    if rule == 'max_age_days':
        last = parse_day(stats.get('latest')) or parse_day(man.get('created'))
        return (last + timedelta(days=int(r.get('days') or 0)) if last else None), f'最新写入 {stats.get("latest")} 后 {r.get("days")} 天'
    if rule in ('keep_last', 'keep_within_days') and d and Path(d).is_dir():
        return None, '按子目录轮换（候选看 candidates）'
    return None, {'forever': '永久保留', 'follows_decision': '跟着决定走', 'review': '待复核'}.get(rule, '')


DELETE_THEN = ('delete', 'move_cold')


def protected(man):
    """唯一副本、法律保留、永久保留：不继承上级的删除型规则，只按自己的清单办。"""
    man = man or {}
    return bool(man.get('unique_copy') or man.get('legal_hold') or (man.get('retention') or {}).get('rule') == 'forever')


def deletes(man):
    """这条保留规则会不会让目录里的东西被删或挪走。"""
    r = (man or {}).get('retention') or {}
    if r.get('rule') in ('keep_last', 'keep_within_days'):
        return True
    return r.get('rule') in ('expires', 'max_age_days') and r.get('then', 'delete') in DELETE_THEN


def protected_below(k, ctx):
    """这一项的整棵子树里（任何一层）有唯一副本、法律保留、永久保留的清单：返回挡住它的那些目录。"""
    own = (ctx or {}).get('units') or {}
    reg = (ctx or {}).get('registry')
    if reg is None:
        reg = ctx['registry'] = load_registry() if ctx is not None else load_registry()
    hits = {Path(own[u][0]).as_posix() for u in own if (u == k or u.startswith(k + '/')) and protected(own[u][1])}
    hits |= {r['path'] for u, r in reg.items() if (u == k or u.startswith(k + '/')) and protected(r.get('manifest'))}
    return sorted(hits)


def rotation_candidates(man, d, ctx=None):
    """按 keep_last / keep_within_days 轮换出去的子目录。返回 (轮换出去的, {被挡住的子目录: [挡住它的目录]})。
    子目录本身有清单的按它自己的办；子目录的整棵子树里任何一层有唯一副本、法律保留、永久保留的清单，这一项也不轮换、不计数。"""
    r = man.get('retention') or {}
    own = (ctx or {}).get('units') or {}
    blocked = {}
    try:
        subs = []
        for e in real_subdirs(d):
            if e.name in SKIP_NAMES:
                continue
            kk = key(e.path)
            hold = protected_below(kk, ctx if ctx is not None else {})
            if hold:
                blocked[Path(e.path).as_posix()] = hold
                continue
            if kk in own or (Path(e.path) / MANIFEST).is_file():
                continue
            subs.append(Path(e.path))
        subs.sort(key=lambda p: (p.stat().st_mtime, p.name), reverse=True)
    except OSError:
        return [], blocked
    if r.get('rule') == 'keep_last':
        return subs[int(r.get('n') or 0):], blocked
    if r.get('rule') == 'keep_within_days' and subs:
        newest = subs[0].stat().st_mtime
        return [s for s in subs if newest - s.stat().st_mtime > int(r.get('days') or 0) * 86400], blocked
    return [], blocked


def evaluate(path, man, errs, stats, ctx):
    codes = []
    t = today()
    if man is None or errs:
        return ['invalid_manifest'], {'errors': errs}
    info = {}
    due, why = retention_due(man, stats, path if man.get('access') == 'open' else None)
    info['retention'] = why
    exp_days = cfg()['expiring_days']
    legal = bool(man.get('legal_hold'))
    if due and not legal:
        if due < t:
            codes.append('expired')
            info['expired_days'] = (t - due).days
        elif man.get('unique_copy') and (due - t).days <= exp_days:
            codes.append('unique_expiring')
            info['expires_in_days'] = (due - t).days
    if man.get('access') == 'open' and (man.get('retention') or {}).get('rule') in ('keep_last', 'keep_within_days') and not legal:
        rot, blocked = rotation_candidates(man, path, ctx)
        if rot:
            codes.append('expired')
            info['rotate_out'] = [p.name for p in rot[:20]]
        if blocked:
            codes.append('rule_conflict')
            info['rotate_blocked'] = '；'.join(f'{Path(c).name} 不轮换（里面有唯一副本或保留：{"、".join(h[:3])}）' for c, h in list(blocked.items())[:10])
    own = ctx.get('units') or {}
    k = key(path)
    if deletes(man):
        kids = [Path(own[u][0]).as_posix() for u in own if u.startswith(k + '/') and protected(own[u][1])]
        if kids:
            codes.append('rule_conflict')
            info['rule_conflict'] = (f'保留规则 {(man.get("retention") or {}).get("rule")} 会删或挪，但下面有唯一副本或保留的子目录：'
                                     + '、'.join(kids[:5]) + '（它们只按自己的清单办，不会被删）')
    if protected(man):
        ups = [Path(own[u][0]).as_posix() for u in own if k.startswith(u + '/') and deletes(own[u][1])]
        if ups:
            codes.append('rule_conflict')
            info['rule_conflict'] = f'上级 {"、".join(ups[:3])} 的保留规则会删或挪，这里是唯一副本或保留：不继承，永远不进删除候选'
            info['never_candidate'] = True
    mc = man.get('min_copies')
    if mc is None and man.get('unique_copy') and man.get('regenerable') == 'no':
        mc = 2
    if mc:
        have = 1 + sum(1 for c in man.get('copies') or [] if isinstance(c, dict) and c.get('path') and abspath(c['path']).exists())
        if have < int(mc):
            codes.append('under_copies')
            info['copies'] = f'{have}/{mc}'
    st = ctx.get('decisions')
    for did in decision_ids(man):
        s = st.get(did) if st is not None else 'current'
        if s is None:
            codes.append('rule_stale')
            info['decision'] = f'{did} 不存在'
        elif s in ('superseded', 'withdrawn'):
            codes.append('rule_stale')
            info['decision'] = f'{did} 已{ {"superseded": "被覆盖", "withdrawn": "撤回"}[s] }'
    if man.get('size_budget_gb') and stats.get('bytes') is not None and stats['bytes'] > float(man['size_budget_gb']) * 1024 ** 3:
        codes.append('over_budget')
    mb = man.get('managed_by')
    if isinstance(mb, dict) and mb.get('success_stamp'):
        f = abspath(mb['success_stamp'])
        age_h = (time.time() - f.stat().st_mtime) / 3600 if f.exists() else None
        if age_h is None or age_h > float(mb.get('max_age_hours') or 48):
            codes.append('managed_stalled')
            info['managed'] = f'{mb.get("name") or f.name} ' + ('从没成功过' if age_h is None else f'{age_h:.0f} 小时没成功')
    if man.get('basis_insufficient'):
        codes.append('weak_basis')
        info['basis'] = '依据不足，按保守值处理；补到证据后 data.py update <id> --set ... --evidence "..."'
    rv = parse_day(man.get('review_by'))
    if not rv and REVIEW_DAYS.get(man.get('tier')) and parse_day(man.get('last_verified')):
        rv = parse_day(man['last_verified']) + timedelta(days=REVIEW_DAYS[man['tier']])
    if rv and rv < t:
        codes.append('review_overdue')
        info['review_by'] = rv.isoformat()
    return list(dict.fromkeys(codes)), info


def report(budget_s=None, write=True):
    prio = low_priority()
    c = cfg()
    budget = float(budget_s or c['budget_s'])
    deadline = time.monotonic() + budget
    ex = excluded_paths()
    reg = load_registry()
    st, resumed = walk(ex, deadline, reg)
    units = {}
    for k, r in reg.items():
        if (r.get('manifest') or {}).get('access') == 'deny':
            units[k] = (Path(r['path']), r['manifest'], [], 'registry')
    for k, u in st['units'].items():
        units[k] = (Path(u['path']), u['man'], u['errs'], u['src'])
    unit_keys = set(units)
    cache = {k: {'ts': time.time(), 'stats': v['stats']} for k, v in st['done'].items()}
    prev = read_json(reports() / 'report.json', {})
    prev_sizes = {x['path_key']: (x.get('bytes'), x.get('at')) for x in prev.get('items', []) if x.get('path_key')}
    ctx = {'decisions': decision_status(), 'links': [tuple(x) for x in st['links']],
           'units': {k: (u[0], u[1]) for k, u in units.items() if u[1]}}
    items, by_id = [], {}
    for k, (p, man, errs, src) in sorted(units.items()):
        acc = (man or {}).get('access', 'open')
        if acc == 'deny' or not p.exists():
            stats = {'bytes': None, 'files': None, 'latest': None, 'partial': False,
                     'note': '禁区：不进去统计' if acc == 'deny' else '目录不在了'}
        elif k in st['done']:
            stats = dict(st['done'][k]['stats'])
        else:
            stats = {'bytes': None, 'files': None, 'latest': None, 'partial': True, 'note': '这次没走到，下次接着算'}
        codes, info = evaluate(p, man, errs, stats, ctx)
        uid = (man or {}).get('id') or slug(p.name)
        by_id.setdefault(uid, []).append(p)
        items.append({'id': uid, 'path': p.as_posix(), 'path_key': k, 'project': (man or {}).get('project') or pconf().get('slug') or '',
                      'tier': (man or {}).get('tier'), 'access': acc, 'unique_copy': (man or {}).get('unique_copy'),
                      'legal_hold': bool((man or {}).get('legal_hold')), 'then': ((man or {}).get('retention') or {}).get('then', 'delete'),
                      'consumers': len((man or {}).get('consumers') or []), 'decision_ids': decision_ids(man) if man else [], 'codes': codes, 'info': info, 'source': src, **stats, 'at': iso(utcnow())})
    for uid, paths in by_id.items():
        if len(paths) > 1:
            for it in items:
                if it['id'] == uid:
                    it['codes'].append('moved')
                    it['info']['moved'] = '同一个 id 出现在：' + '、'.join(p.as_posix() for p in paths)
    thr = float(c['no_manifest_gb']) * 1024 ** 3
    names = {n.casefold() for n in c['data_dir_names']}
    sizes = {k: (Path(v['path']), v['depth'], v['stats']) for k, v in st['done'].items()
             if not v['unit'] and not covered(Path(v['path']), unit_keys)}
    roots = walk_roots()
    named = {}                                       # 名字或路径对上规则表的候选：整个按它判，里面的子目录不再单独出清单
    for k, (d, depth, stats) in sizes.items():
        rid, _ = rule_by_name(d, next((r for r in roots if under(d, r)), None))
        if rid:
            named[k] = rid
    cred_hint = {k for k, v in st['done'].items() if v.get('cred') and k in sizes}
    flagged = []
    flagged_below = {}                               # 上级目录 key → 它下面已标记目录的大小之和（每标记一个，往上加到各级上级）
    cred_covered = set()                             # 下面已经有一个带凭据迹象的目录出了清单的上级

    def ancestors(k):
        while '/' in k:
            k = k.rsplit('/', 1)[0]
            yield k
    for k, (d, depth, stats) in sorted(sizes.items(), key=lambda x: -x[1][1]):
        up_rule = next((named[a] for a in ancestors(k) if a in named), None)
        if up_rule and (up_rule in ABSORB_RULES or named.get(k) in (None, up_rule)):
            continue                                 # 上级的名字已经说明了它是什么（node_modules 里的包、build 里的子目录）；子目录自己的名字对上别的规则才单独判
        must = named.get(k) == 'credential' or (k in cred_hint and k not in cred_covered)
        if k in named and stats['bytes'] > 0 or must:
            pass                                     # 名字对上规则表、或者有凭据迹象：再小也出清单
        else:
            if stats['bytes'] < thr and d.name.casefold() not in names:
                continue
            if stats['bytes'] < thr and stats['bytes'] < 1024 * 1024:
                continue                                    # 名字像数据目录但几乎是空的：不报
        heavy_children = 0 if must or k in named else flagged_below.get(k, 0)
        if heavy_children >= 0.5 * stats['bytes'] and stats['bytes'] > 0:
            continue
        flagged.append((d, stats))
        for up in ancestors(k):
            flagged_below[up] = flagged_below.get(up, 0) + stats['bytes']
            if k in cred_hint or named.get(k) == 'credential':
                cred_covered.add(up)
    for d, stats in flagged:
        items.append({'id': None, 'path': d.as_posix(), 'path_key': key(d), 'project': pconf().get('slug') or '', 'tier': None, 'access': None,
                      'codes': ['no_manifest'], 'info': {}, 'source': 'walk', **stats, 'at': iso(utcnow())})
    refctx = dict(ctx)
    unit_paths = [p for p, *_ in units.values()]
    for it in items:
        if it['source'] != 'walk' and it.get('consumers', 0) == 0 and it['access'] == 'open' and time.monotonic() < deadline + 30:
            last = parse_day(it.get('latest'))
            if last and (today() - last).days >= int(c['orphan_days']):
                ev = refs_for(Path(it['path']), it['id'], ex, unit_paths, deadline + 30, refctx)
                it['refs'] = len(ev)
                if not ev:
                    it['codes'].append('orphan_hint')
        if not it['codes']:
            it['codes'] = ['ok']
        it['level'] = min(LEVEL[x] for x in it['codes'])
    # 24 小时内增长报警 → 收件箱
    alerts = []
    gthr = float(c['growth_alert_gb']) * 1024 ** 3
    for it in items:
        old = prev_sizes.get(it['path_key'])
        if old and old[0] is not None and it.get('bytes') is not None and it['bytes'] - old[0] > gthr:
            alerts.append(it)
    items.sort(key=lambda x: (x['project'], x['level'], -(x.get('bytes') or 0)))
    uw = read_json(reports() / 'unwritable.json', {})
    uw = {k: v for k, v in uw.items() if k not in unit_keys}             # 后来有了清单的不再列
    res = {'at': iso(utcnow()), 'complete': bool(st['complete']), 'items': items, 'excluded': len(ex), 'dirs_scanned': st['dirs'], 'priority': prio,
           'unreadable': st.get('unreadable') or [], 'unwritable': list(uw.values()),
           'central': [it['path'] for it in items if it.get('source') == 'central'],
           'resumed': resumed, 'checkpoint': st.get('checkpoint')}
    if write:
        write_json(reports() / 'report.json', res)
        write_json(reports() / 'cache.json', cache)
        (reports() / 'SUMMARY.md').write_text(summary_md(res), encoding='utf-8')
        for it in alerts:
            inbox = ROOT / 'ops' / 'inbox.py'
            if inbox.is_file() and ('no_manifest' in it['codes'] or 'over_budget' in it['codes']):
                subprocess.run([sys.executable, '-I', str(inbox), 'send', '--task', f'data-growth/{it["id"] or slug(Path(it["path"]).name)}',
                                '--status', 'NEED_DECISION', '--summary', f'{it["path"]} 24 小时内长了 {human(it["bytes"] - prev_sizes[it["path_key"]][0])}，'
                                + ('没有清单' if 'no_manifest' in it['codes'] else '超过预算'),
                                '--recommend', '看 ops/data/SUMMARY.md，补清单或清理', '--file', (reports() / 'SUMMARY.md').as_posix()],
                               capture_output=True, timeout=30)
    return res


def head(it):
    acc = {'open': '', 'metadata_only': ' | 只看元数据', 'deny': ' | 禁区'}.get(it.get('access') or '', '')
    bits = [it.get('tier') or '无清单', f'最新写入 {it.get("latest") or "—"}']
    info = it.get('info') or {}
    if 'expired_days' in info:
        bits.append(f'过期 {info["expired_days"]} 天')
    if 'expires_in_days' in info:
        bits.append(f'{info["expires_in_days"]} 天后到期')
    bits.append(human(it.get('bytes')) + ('（没算完）' if it.get('partial') else ''))
    return f'[{" | ".join(bits)}{acc}] {",".join(it["codes"])} {it.get("id") or "（无 id）"} {it["path"]}'


def summary_md(res):
    L = ['# 数据目录摘要', '', f'（data.py report 生成，{res["at"]}；' + ('扫完了' if res['complete'] else '没扫完，下次接着算')
         + f'；本次走了 {res.get("dirs_scanned", "?")} 个目录，进程优先级 {res.get("priority", "?")}。只读，没删任何东西。）', '']
    byproj = {}
    for it in res['items']:
        byproj.setdefault(it['project'] or '（未写项目）', []).append(it)
    for proj, items in sorted(byproj.items()):
        L += [f'## {proj}', '']
        for lv in range(5):
            group = [x for x in items if x['level'] == lv]
            if group:
                L.append(f'### {LEVEL_ZH[lv]}（{len(group)}）')
                L += [f'- {head(x)}' + (f'　{"；".join(f"{k}：{v}" for k, v in x["info"].items() if k not in ("retention",))}' if x.get('info') else '')
                      for x in group]
                L.append('')
    if res.get('unreadable'):
        L += [f'## 读不了的目录（权限）（{len(res["unreadable"])}）', '', '扫描时打不开，跳过了；没改它们的权限。', '']
        L += [f'- {p}（{why}）' for p, why in res['unreadable'][:50]]
        L.append('')
    if res.get('unwritable'):
        L += [f'## 无法写清单（只读/权限）（{len(res["unwritable"])}）', '', '目录写不进，跳过了；没改它们的权限。要它们也有清单，把 readonly_manifests 设成 central（缺省），清单集中存到 ops/data/manifests/。', '']
        L += [f'- {x["path"]}（{x["why"]}）' for x in res['unwritable'][:50]]
        L.append('')
    if res.get('central'):
        L += [f'## 清单集中存放（目录只读）（{len(res["central"])}）', '', '这些目录写不进，清单在 ops/data/manifests/<id>.json，扫描器按路径认。', '']
        L += [f'- {p}' for p in res['central'][:50]]
        L.append('')
    weak = [x for x in res['items'] if 'weak_basis' in x['codes']]
    if weak:
        L += [f'## 依据不足、按保守值处理（{len(weak)}）', '',
              '这些目录按 deny、唯一副本、待复核写了清单。智能体补查证据（谁产生的、谁在用、里面是什么）后用 data.py update <id> 改，不用问用户。', '']
        L += [f'- {x.get("id")} {x["path"]}（{human(x.get("bytes"))}）' for x in weak]
        L.append('')
    L += ['状态码：ok 正常；no_manifest 大目录没清单；invalid_manifest 清单坏了；expired 过期（看 candidates）；unique_expiring 唯一副本快到期；'
          'under_copies 副本不够；orphan_hint 没人引用也没人写；rule_stale 跟着的决定已失效；over_budget 超预算；managed_stalled 自动清理卡住；'
          'review_overdue 该复核了；moved 同一个 id 出现在两处；weak_basis 依据不足、按保守值写的；rule_conflict 上级的删除型规则碰到唯一副本或保留的子目录。']
    return '\n'.join(L) + '\n'


# ---------- 新建、草稿、确认 ----------

def project_slug():
    return slug(str(pconf().get('slug') or ROOT.name))


def retention_from(a):
    rule = a.retention or ('max_age_days' if a.tier == 'scratch' else 'review')
    r = {'rule': rule}
    if rule == 'max_age_days':
        r['days'] = a.days or 7
    elif rule == 'expires':
        if not a.expires:
            raise Fail('retention 是 expires，要写 --expires YYYY-MM-DD')
        r['at'] = a.expires
    elif rule in ('keep_last',):
        r['n'] = a.keep or 3
    elif rule == 'keep_within_days':
        r['days'] = a.days or 7
    elif rule == 'follows_decision':
        if not a.decision:
            raise Fail('retention 是 follows_decision，要写 --decision <决定 id>')
        r['decision'] = a.decision
    if a.then:
        r['then'] = a.then
    return r


def path_hash(path):
    """路径的短哈希：同名目录（比如每个 worktree 里都有的 build）也能分开。"""
    return hashlib.sha1(key(abspath(path)).encode('utf-8')).hexdigest()[:6]


def auto_fields(path, base=None):
    now = utcnow()
    base = dict(base or {})
    base.setdefault('schema', SCHEMA)
    base.setdefault('id', f'{project_slug()}-{slug(Path(path).name)}-{path_hash(path)}-{now:%Y%m%d}')
    base.setdefault('project', project_slug())
    base.setdefault('created', iso(now))
    base.setdefault('created_by', {'agent': os.environ.get('AGENT_NAME') or 'agent', 'session': os.environ.get('AGENT_SESSION', ''),
                                   'task': os.environ.get('AGENT_TASK', '')})
    return base


def cmd_new(a):
    d = abspath(a.dir)
    if is_excluded(d, excluded_paths()):
        raise Fail('这个位置在禁区里，不在这里建目录')
    if is_project_or_above(d):
        raise Fail('这是项目根或它的上级，不是数据目录：清单写在具体的数据目录里')
    if (d / MANIFEST).exists():
        raise Fail(f'已经有清单了：{(d / MANIFEST).as_posix()}')
    man = auto_fields(d, {'purpose': a.purpose, 'owner_line': a.owner_line or '', 'regenerable': a.regenerable,
                          'unique_copy': bool(a.unique_copy), 'tier': a.tier, 'retention': retention_from(a), 'access': a.access,
                          'last_verified': today().isoformat()})
    if a.task:
        man['created_by']['task'] = a.task
    if a.regenerate:
        man['regenerate'] = a.regenerate
    if a.legal_hold:
        man['legal_hold'] = True
    errs = validate(man)
    if errs:
        raise Fail('清单不合格：' + '；'.join(errs))
    d.mkdir(parents=True, exist_ok=True)
    write_json(d / MANIFEST, man)
    register(d, man)
    msg = f'已建 {d.as_posix()}，清单 {MANIFEST}（id {man["id"]}，{a.tier}，{man["retention"]["rule"]}，access {a.access}）'
    if a.access != 'open':
        msg += '\n' + guard_sync()
    return msg


def _glob_rx(pats):
    return [re.compile(re.escape(p.casefold()).replace(r'\*\*', '.*').replace(r'\*', '[^/]*').replace(r'\?', '.') + '$') for p in pats]


def sample_names(d):
    """抽样：前几层的 (类型, 名字, 大小)（不读内容，不进链接和 junction，不进禁区），最多 SAMPLE_FILES 个。顶层的 .git 记成 ('git', ...)。"""
    out, stack, ex = [], [(Path(d), 0)], excluded_paths()
    while stack and len(out) < SAMPLE_FILES:
        cur, depth = stack.pop()
        try:
            with os.scandir(cur) as it:
                for e in it:
                    if depth == 0 and e.name == '.git':
                        out.append(('git', '.git', 0))
                        continue
                    if is_link_entry(e):
                        continue
                    if e.is_dir(follow_symlinks=False):
                        if depth < SAMPLE_DEPTH and not is_excluded(Path(e.path), ex) and e.name not in SKIP_NAMES:
                            stack.append((Path(e.path), depth + 1))
                            out.append(('dir', e.name.casefold(), 0))
                    else:
                        try:
                            size = e.stat(follow_symlinks=False).st_size
                        except OSError:
                            size = 0
                        out.append(('file', e.name.casefold(), size))
                    if len(out) >= SAMPLE_FILES:
                        break
        except OSError:
            pass
    return out


SOURCE_STRONG = {'.py', '.js', '.mjs', '.cjs', '.ts', '.tsx', '.jsx', '.java', '.kt', '.c', '.h', '.cc', '.cpp', '.hpp', '.cs', '.go', '.rs',
                 '.rb', '.php', '.swift', '.m', '.sh', '.ps1', '.psm1', '.bat', '.cmd', '.vue', '.scala', '.lua', '.r', '.sql', '.html', '.css'}
SOURCE_SOFT = {'.md', '.json', '.yaml', '.yml', '.toml', '.ini', '.cfg', '.txt', '.xml', '.gradle', '.properties', '.lock', '.svg', '.rst', '.tex'}


def looks_like_source(files):
    """抽样里六成以上是源码和配置、而且至少两成是真正的源码：代码目录，不是数据目录。"""
    if len(files) < 2:
        return False
    ext = [os.path.splitext(f)[1] for f in files]
    strong = sum(1 for e in ext if e in SOURCE_STRONG)
    soft = sum(1 for e in ext if e in SOURCE_SOFT)
    return (strong + soft) / len(files) >= 0.6 and strong / len(files) >= 0.2


def _by_files(r, files, sizes=None):
    """按扩展名分布判：该类文件的个数占比或字节占比到 share（缺省 0.6）就算；凭据类出现一个就算。"""
    rx = _glob_rx(r['files'])
    hit = [i for i, f in enumerate(files) if any(x.fullmatch(f) for x in rx)]
    share = r.get('share', 0.6)
    if not hit:
        return None
    n_share = len(hit) / len(files)
    b_total = sum(sizes or []) or 0
    b_share = (sum(sizes[i] for i in hit) / b_total) if sizes and b_total else 0
    if share == 0.0 or n_share >= share or b_share >= share:
        return (f'扩展名分布：{r["label"]}类文件 {len(hit)}/{len(files)} 个（按个数 {n_share:.0%}，按字节 {b_share:.0%}，比如 {files[hit[0]]}），'
                f'对上规则 {r["id"]}')
    return None


def git_facts(p):
    """(是不是 git 工作区里, 是不是被 .gitignore 忽略, 有没有远端)。git 不在就全 None。"""
    if not shutil.which('git'):
        return None, None, None
    try:
        r = subprocess.run(['git', '-C', str(p), 'rev-parse', '--is-inside-work-tree'], capture_output=True, timeout=5)
        inside = r.returncode == 0 and r.stdout.strip() == b'true'
        if not inside:
            return False, None, None
        ig = subprocess.run(['git', '-C', str(p.parent), 'check-ignore', '-q', str(p)], capture_output=True, timeout=5).returncode == 0
        rem = subprocess.run(['git', '-C', str(p), 'remote'], capture_output=True, timeout=5)
        return True, ig, bool(rem.stdout.strip())
    except (OSError, subprocess.SubprocessError):
        return None, None, None


WRITE_HINT = re.compile(r'(out(put)?|dest|target|save|write|export|dump|log|mkdir|copy|robocopy|xcopy|archive|backup|-o\b|>)', re.I)


def classify(path, root=None, refs=None, stats=None):
    """按规则表判定一个目录。返回 (字段, 依据, 规则 id)。规则 id：命中的规则；'source-code' 表示是代码目录、不出清单；
    None 表示依据不足、返回保守值。先后：
      凭据（名字、路径、文件）→ 其余规则的名字和路径 → 标记文件（PG_VERSION 等）、WAL 段 → git 仓库根 → 代码目录 →
      扩展名分布（个数或字节占比）→ 被 .gitignore 忽略 → 项目脚本或计划任务写它 → 保守值。
    另外：一年没写入的，tier 记 cold 并写依据。"""
    p = Path(path)
    rel = key(p)[len(key(root)) + 1:] if root and under(p, root) else key(p)
    smp = sample_names(p)
    files = [n for k, n, _ in smp if k == 'file']
    sizes = [z for k, _, z in smp if k == 'file']
    subdirs = {n for k, n, _ in smp if k == 'dir'}
    has_git = any(k == 'git' for k, _, _ in smp)
    by_name, how = rule_by_name(p, root)
    rules = {r['id']: r for r in RULE_TABLE}

    def done(r, why, extra=None):
        fields = json.loads(json.dumps(r['set']))
        basis = {k: why for k in fields}
        if extra:
            fields.update(extra[0])
            basis.update(extra[1])
        last = parse_day((stats or {}).get('latest'))
        if last and (today() - last).days >= COLD_DAYS and fields.get('tier') in ('hot', 'scratch'):
            fields['tier'] = 'cold'
            basis['tier'] = f'最近一次写入是 {last.isoformat()}，{(today() - last).days} 天没写过：冷目录'
        fields, basis = apply_override(fields, basis, r['id'], p)
        return fields, basis, r['id']

    def name_why(r):
        return (f'目录名 {p.name} 对上规则 {r["id"]}（{r["label"]}）' if how == 'name' else f'路径 {rel} 对上规则 {r["id"]}（{r["label"]}）')
    cred = rules['credential']
    if by_name == 'credential':
        return done(cred, name_why(cred))
    why = _by_files(cred, files) if files else None
    if why:
        return done(cred, why)
    if by_name:
        return done(rules[by_name], name_why(rules[by_name]))
    mk = [m for m in rules['database'].get('markers') or [] if m in files]
    wal = [f for f in files if WAL_RX.match(f)]
    if mk or (files and len(wal) / len(files) >= 0.5):
        return done(rules['database'], f'有数据库的标记文件 {mk[0]}' if mk else f'{len(wal)}/{len(files)} 个文件是数据库 WAL 段（{wal[0]}）')
    if has_git:
        inside, _, remote = git_facts(p)
        r = rules['git-checkout']
        extra = None if remote is not False else ({'unique_copy': True}, {'unique_copy': '没有配置远端：本地这份可能是唯一的'})
        return done(r, '顶层有 .git：是代码仓库的检出（工作区或 worktree）' + ('，配了远端，可以重新拉' if remote else ''), extra)
    if looks_like_source(files):
        return None, {'all': f'抽样 {len(files)} 个文件大多是源码和配置：代码目录，不是数据目录，不出清单'}, 'source-code'
    for r in RULE_TABLE[1:]:
        if not r.get('files') or not files:
            continue
        why = _by_files(r, files, sizes)
        if not why and r['id'] == 'build-output' and subdirs & {'build', '.gradle', 'intermediates', 'obj', '.cxx'}:
            share = sum(1 for f in files if any(x.fullmatch(f) for x in _glob_rx(r['files']))) / len(files)
            if share >= 0.3:
                why = f'子目录有 {"、".join(sorted(subdirs & {"build", ".gradle", "intermediates", "obj", ".cxx"}))}，抽样里三成以上是编译产物，对上规则 build-output'
        if why:
            return done(r, why)
    if subdirs & {'.gradle', 'intermediates', '.cxx'} or {'gradlew', 'build.gradle', 'build.gradle.kts', 'cmakelists.txt', 'package.json'} & set(files):
        if subdirs & {'build', '.gradle', 'intermediates', '.cxx', 'node_modules'}:
            return done(rules['build-output'], f'有构建工具的特征（{"、".join(sorted((subdirs & {"build", ".gradle", "intermediates", ".cxx", "node_modules"}) | ({"gradlew", "build.gradle", "package.json"} & set(files))))}）：构建目录，产物可重建')
    inside, ignored, _ = git_facts(p) if files or subdirs else (None, None, None)
    if inside and ignored:
        return done(rules['git-ignored'], f'在 git 工作区里，被 .gitignore 忽略（{rel}）：通常是可重建的产物')
    writers = [e for e in refs or [] if e.get('kind') in ('code', 'scheduled_task', 'config') and WRITE_HINT.search(e.get('line') or '')]
    if writers:
        w = writers[0]
        return done(rules['produced-by-script'], f'{ {"code": "脚本", "scheduled_task": "计划任务", "config": "配置"}[w["kind"]] } {w["where"]} 往这里写（{(w.get("line") or "").strip()[:80]}）：按产物重新生成')
    fields = dict(CONSERVATIVE)
    why = f'目录名 {p.name}、路径、标记文件、扩展名分布（抽样 {len(files)} 个）、git、写入它的脚本都没对上：依据不足，按保守值处理（deny、唯一副本、待复核），等补查证据'
    basis = {k: why for k in fields}
    fields, basis = apply_override(fields, basis, None, p)
    last = parse_day((stats or {}).get('latest'))
    if last and (today() - last).days >= COLD_DAYS:
        fields['tier'] = 'cold'
        basis['tier'] = f'最近一次写入是 {last.isoformat()}，{(today() - last).days} 天没写过：冷目录（其余仍按保守值）'
    return fields, basis, None


def is_credential(man, path=None):
    if (man or {}).get('sensitivity') == 'credential' or (man or {}).get('rule') == 'credential':
        return True
    if path is not None:
        _, _, rid = classify(path)
        return rid == 'credential'
    return False


OVERRIDE_RULES = ('credential', 'account-evidence', 'originals')   # credential_access（旧写法）缺省覆盖的三类
CATEGORY_ALIASES = {'account': 'account-evidence', 'accounts': 'account-evidence', 'archive_original': 'originals', 'original': 'originals',
                    'originals': 'originals', 'vm': 'vm-image', 'archive': 'bundle', 'archives': 'bundle', 'db': 'database',
                    'media': 'media-originals', 'build': 'build-output', 'cache': 'package-cache', 'log': 'logs', 'tmp': 'temp',
                    'screenshot': 'screenshots', 'git': 'git-checkout', 'conservative': 'conservative'}
ORDER = {'deny': 2, 'metadata_only': 1, 'open': 0}


_OV_CACHE = {}


def override_conf():
    """项目覆盖：返回 ({规则 id: 覆盖}, [不生效的原因])。按 project.json 和决定目录的修改时间缓存。"""
    stamp = []
    for f in (ROOT / 'project.json', ROOT / 'knowledge' / 'decisions'):
        try:
            stamp.append(f.stat().st_mtime_ns)
        except OSError:
            stamp.append(0)
    stamp = tuple(stamp)
    if stamp not in _OV_CACHE:
        _OV_CACHE.clear()
        _OV_CACHE[stamp] = _override_conf()
    return _OV_CACHE[stamp]


def _paths_of(raws):
    out = []
    for raw in raws or []:
        raw = str(raw)
        if any(ch in raw for ch in '*?['):
            pat = raw.replace('\\', '/').casefold()
            if not Path(pat).is_absolute() and not re.match(r'^[a-z]:/', pat):
                pat = key(ROOT) + '/' + pat.lstrip('./')
            out.append(('glob', re.compile(re.escape(pat).replace(r'\*\*', '.*').replace(r'\*', '[^/]*').replace(r'\?', '.') + '$')))
        else:
            out.append(abspath(raw))
    return out


def _check_decision(did, label):
    """决定 id 要写、要在知识库里、要现行。返回 (不生效的原因或 None, 备注)。"""
    if not did:
        return f'{label}没写依据的决定 id，不生效', ''
    st = decision_status()
    if st is None:
        return None, '（本项目没装知识库，没法核对决定是否现行）'
    if did not in st:
        return f'{label}写的决定 {did} 在知识库里找不到，不生效', ''
    if st[did] in ('superseded', 'withdrawn'):
        return f'{label}写的决定 {did} 已{ {"superseded": "被覆盖", "withdrawn": "撤回"}[st[did]] }，不生效', ''
    return None, ''


def _override_conf():
    pj = pconf()
    o = dict(((pj.get('modules') or {}).get(MOD) or {}).get('config') or {})
    o.update(pj.get('data') if isinstance(pj.get('data'), dict) else {})
    known = {r['id'] for r in RULE_TABLE} | {'conservative'}
    ov, whys = {}, []
    acc = o.get('credential_access')                  # 旧写法：credential_access 是 access_overrides 的特例
    if acc and acc != 'deny':
        did = str(o.get('credential_access_decision') or '').strip()
        why, note = _check_decision(did, '声明了 credential_access，但 credential_access_decision ')
        if acc not in ('open', 'metadata_only'):
            whys.append(f'credential_access 只能是 open 或 metadata_only（现在是 {acc}），不生效')
        elif why:
            whys.append(why.replace('credential_access_decision 没写', '没写').replace('但 credential_access_decision 写的', 'credential_access_decision 写的'))
        else:
            paths = _paths_of(o.get('credential_access_paths'))
            for rid in [r for r in (o.get('credential_access_rules') or OVERRIDE_RULES) if r in OVERRIDE_RULES]:
                ov[rid] = {'rule': rid, 'access': acc, 'decision': did, 'paths': paths, 'note': note, 'source': 'credential_access'}
    for cat, spec in (o.get('access_overrides') or {}).items():
        rid = CATEGORY_ALIASES.get(str(cat).casefold(), str(cat))
        label = f'access_overrides.{cat} '
        if rid not in known:
            whys.append(f'{label}不是规则表里的类别（data.py rules 看有哪些），不生效')
            continue
        spec = spec if isinstance(spec, dict) else {'access': spec}
        acc = spec.get('access')
        if acc not in ACCESS:
            whys.append(f'{label}的 access 只能是 open、metadata_only、deny（现在是 {acc}），不生效')
            continue
        did = str(spec.get('decision') or '').strip()
        why, note = _check_decision(did, label)
        if why:
            whys.append(why)
            continue
        ov[rid] = {'rule': rid, 'access': acc, 'decision': did, 'paths': _paths_of(spec.get('paths')), 'note': note, 'source': f'access_overrides.{cat}'}
    return ov, whys


def override_for(path, rid, ov=None):
    """这个目录、这条规则，有没有生效的项目覆盖。用户级隐私禁区和项目 guard.deny_paths 列出的一律没有。"""
    ov = ov if ov is not None else override_conf()[0]
    e = (ov or {}).get(rid or 'conservative')
    if not e:
        return None
    p = Path(path)
    if is_excluded(p, excluded_paths()):
        return None
    if e['paths']:
        k = key(p)
        if not any((x[1].match(k) or x[1].match(k + '/x')) if isinstance(x, tuple) else under(p, x) for x in e['paths']):
            return None
    return e


def apply_override(fields, basis, rid, path):
    e = override_for(path, rid)
    fields['access_source'] = f'rule:{rid}' if rid else 'conservative'
    if e:
        old = fields.get('access')
        fields['access'] = e['access']
        fields['access_source'] = f'override:{e["decision"]}'
        basis['access'] = f'项目覆盖：{e["decision"]}（{e["source"]}；规则 {rid or "保守值"} 缺省 {old}，本项目按决定为 {e["access"]}）{e["note"]}'
    return fields, basis


def check_downgrade(old, new, path, evidence):
    """deny / metadata_only 降成更开放的：要写证据，凭据类不许降，禁区里的不许动。"""
    order = ORDER
    if order.get(new.get('access'), 2) >= order.get((old or {}).get('access'), 2):
        return
    if is_excluded(Path(path), excluded_paths()):
        raise Fail('这个目录在用户级隐私禁区或项目守卫禁区里：不改它的 access')
    rid = (old or {}).get('rule') or new.get('rule') or classify(path)[2]
    ov = override_for(path, rid)
    if ov and order.get(new['access'], 2) >= order[ov['access']]:
        new.setdefault('basis', {})['access'] = f'项目覆盖：{ov["decision"]}（{ov["source"]}；从 {old.get("access")} 改为 {new["access"]}）' + (
            f'；{evidence.strip()}' if (evidence or '').strip() else '')
        new['access_source'] = f'override:{ov["decision"]}'
        return
    if is_credential(old) or is_credential(new, path):
        raise Fail('凭据类目录（凭据、登录态、令牌、密钥）不许降成 ' + new['access']
                   + '：本项目没有生效的覆盖（project.json 的 data.access_overrides.credential，或旧写法 credential_access，都要带决定 id）')
    if not (evidence or '').strip():
        raise Fail(f'access 从 {old.get("access")} 降成 {new["access"]}：要写 --evidence "<证据：哪里能看出它不敏感、能读>"')
    new.setdefault('basis', {})['access'] = f'从 {old.get("access")} 降成 {new["access"]}：{evidence.strip()}'
    new['access_source'] = 'evidence'


def auto_purpose(p, it, rid, label):
    size = f'{human(it.get("bytes"))}，{it.get("files")} 个文件，最新写入 {it.get("latest")}'
    if rid:
        return f'{label}：{p.name}（{size}；按规则 {rid} 判定）'
    return f'依据不足，按保守值处理：{p.name}（{size}；等补查用途）'


def cmd_draft(a):
    res = read_json(reports() / 'report.json', None) or report()
    loose = [x for x in res['items'] if 'no_manifest' in x['codes']]
    loose.sort(key=lambda x: -(x.get('bytes') or 0))
    dd = reports() / 'drafts'
    dd.mkdir(parents=True, exist_ok=True)
    ex = excluded_paths()
    units = [Path(x['path']) for x in res['items'] if x.get('id')]
    ctx = {}
    deadline = time.monotonic() + float(cfg()['budget_s'])
    made, clash, code_dirs = [], [], []
    roots = scan_roots()
    labels = {r['id']: r['label'] for r in RULE_TABLE}
    for it in loose:
        p = Path(it['path'])
        if is_excluded(p, ex):                       # 禁区里的不出草稿
            continue
        root = next((r for r in roots if under(p, r)), None)
        ev = refs_for(p, None, ex, units, deadline, ctx)
        fields, basis, rid = classify(p, root, refs=ev, stats=it)
        if rid == 'source-code':
            code_dirs.append(p.as_posix())
            continue
        twins = [x for x in loose if x is not it and Path(x['path']).name.casefold() == p.name.casefold()
                 and x.get('bytes') == it.get('bytes') and x.get('files') == it.get('files') and (it.get('bytes') or 0) > 0]
        if twins and fields.get('unique_copy'):
            fields['unique_copy'] = False
            fields['copies'] = [{'path': x['path'], 'kind': 'same-name-same-size'} for x in twins[:5]]
            basis['unique_copy'] = f'同名、同大小（{human(it.get("bytes"))}，{it.get("files")} 个文件）的目录还有 {len(twins)} 个，比如 {twins[0]["path"]}：互为副本'
        man = auto_fields(p, {'status': 'draft', 'purpose': auto_purpose(p, it, rid, labels.get(rid, '')), **fields, 'last_verified': '',
                              'consumers': [{'kind': e['kind'], 'ref': e['where']} for e in ev[:10]]})
        man['basis'] = dict(basis, purpose=basis.get('access', ''))
        if rid:
            man['rule'] = rid
        else:
            man['basis_insufficient'] = True
        man['draft_target'] = p.as_posix()
        f = dd / f'{man["id"]}.json'
        old = read_json(f, None) if f.exists() else None
        if (old and old.get('draft_target') != man['draft_target']) or any(m['id'] == man['id'] for m, _ in made):
            clash.append(f'{man["id"]}：{p.as_posix()} 和 {(old or {}).get("draft_target") or "这一批里的另一个目录"}')
            continue                                 # 重名不覆盖，报出来
        write_json(f, man)
        made.append((man, it))
    bs = int(a.batch_size or cfg()['batch_size'])
    batches = [made[i:i + bs] for i in range(0, len(made), bs)]
    for n, b in enumerate(batches, 1):
        L = [f'# 清单草稿 第 {n} 批（共 {len(batches)} 批，按大小从大到小）', '',
             '智能体按规则表判定，每个字段带一行依据；智能体核对证据、补全字段后运行 data.py confirm <草稿 id>（或 data.py auto 一次全写）。',
             '依据不足的已按保守值（deny、唯一副本、review）填，照样写入，报告里列为 weak_basis，等补查证据后用 data.py update 改。用户只确认删除。', '',
             '| 草稿 id | 目录 | 大小 | 规则 | tier | access | 依据 | 引用证据 |', '|---|---|---|---|---|---|---|---|']
        for man, it in b:
            ev = '；'.join(f'{c["kind"]}:{c["ref"]}' for c in man['consumers'][:3]) or '无'
            L.append(f'| `{man["id"]}` | {it["path"]} | {human(it.get("bytes"))} | {man.get("rule") or "依据不足"} | {man["tier"]} | {man["access"]} | '
                     f'{man["basis"]["access"]} | {ev} |')
        (dd / f'BATCH-{n:02d}.md').write_text('\n'.join(L) + '\n', encoding='utf-8')
    msg = f'草稿 {len(made)} 份，分 {len(batches)} 批：{dd.as_posix()}（BATCH-01.md 起）。草稿不写进数据目录，确认后才写'
    if clash:
        msg += f'\n重名没写 {len(clash)} 份（不覆盖已有的草稿）：' + '；'.join(clash[:10])
    if code_dirs:
        msg += f'\n代码目录 {len(code_dirs)} 个，不是数据目录，没出草稿：' + '、'.join(code_dirs[:5])
    return msg


def cmd_confirm(a, sync=True):
    f = reports() / 'drafts' / f'{a.id}.json'
    if not f.is_file():
        raise Fail(f'没有这份草稿：{a.id}')
    man = read_json(f, {})
    target = Path(man.pop('draft_target'))
    man.pop('status', None)
    if is_excluded(target, excluded_paths()):
        raise Fail('这个目录在用户级隐私禁区或项目守卫禁区里：不写清单')
    if is_project_or_above(target):
        raise Fail('这是项目根或它的上级，不是数据目录：不写清单')
    before = dict(man)
    apply_sets(man, a.set, getattr(a, 'evidence', None))
    check_downgrade(before, man, target, getattr(a, 'evidence', None))
    if before.get('basis_insufficient') and any(kv.split('=', 1)[0].strip() in ('purpose', 'access', 'tier', 'regenerable', 'unique_copy', 'retention')
                                                 for kv in a.set or []) and (getattr(a, 'evidence', '') or '').strip():
        man.pop('basis_insufficient', None)
    man['last_verified'] = today().isoformat()
    errs = validate(man)
    if errs:
        raise Fail('清单不合格：' + '；'.join(errs))
    if (target / MANIFEST).exists() or ((load_registry().get(key(target)) or {}).get('manifest') or {}).get('manifest_store') == 'central':
        raise Fail(f'目录已经有清单：{target.as_posix()}')
    try:
        where = write_manifest(target, man)
    except Fail as e:
        note_unwritable(target, str(e))
        raise
    register(target, man)
    os.replace(f, f.with_name(f.name + '.confirmed'))
    msg_where = (target / MANIFEST).as_posix() if where == 'dir' else f'{(central_dir() / (man["id"] + ".json")).as_posix()}（目录只读，清单集中存放）'
    return f'已写 {msg_where}' + ('\n' + guard_sync() if man['access'] != 'open' and sync else '')


def apply_sets(man, sets, evidence=None):
    for kv in sets or []:
        k, _, v = kv.partition('=')
        k = k.strip()
        man[k] = json.loads(v) if v[:1] in '{[' or v in ('true', 'false') or re.fullmatch(r'-?\d+(\.\d+)?', v) else v
        if evidence:
            man.setdefault('basis', {})[k] = evidence.strip()


def cmd_auto(a):
    """草稿 → 按规则表判定 → 直接写进各目录。依据不足的按保守值写；禁区里的不碰；已经有清单的不覆盖。"""
    rep = report()
    msg = cmd_draft(argparse.Namespace(batch_size=None))
    dd = reports() / 'drafts'
    res = read_json(reports() / 'report.json', {})
    want = {key(x['path']) for x in res.get('items', []) if 'no_manifest' in x['codes']}
    done, weak, skipped, by_rule, central = [], [], [], {}, []
    for f in sorted(dd.glob('*.json')):
        man = read_json(f, {})
        t = man.get('draft_target')
        if not t or key(t) not in want:
            continue
        if (Path(t) / MANIFEST).exists():
            skipped.append(f'{t}（已有清单）')
            continue
        by_rule[man.get('rule') or '依据不足'] = by_rule.get(man.get('rule') or '依据不足', 0) + 1
        if a.dry_run:
            continue
        try:
            r = cmd_confirm(argparse.Namespace(id=f.stem, set=[], evidence=None), sync=False)
        except (Fail, OSError) as e:
            skipped.append(f'{t}（{e}）')
            if isinstance(e, OSError):
                note_unwritable(t, f'{e.__class__.__name__}')
            continue
        if '集中存放' in r:
            central.append(t)
        (weak if man.get('basis_insufficient') else done).append(t)
    out = [msg.splitlines()[0], '判定：' + '、'.join(f'{k} {v}' for k, v in sorted(by_rule.items())) if by_rule else '没有要补清单的目录']
    out += [ln for ln in msg.splitlines()[1:] if ln.startswith('代码目录')]
    if a.dry_run:
        return '\n'.join(out + ['（--dry-run：没写）'])
    out.append(f'已写清单 {len(done) + len(weak)} 个，其中依据不足、按保守值处理 {len(weak)} 个（报告里是 weak_basis，补到证据后 data.py update <id> 改）')
    if central:
        out.append(f'目录只读、清单集中存放在 {central_dir().as_posix()}/ 的 {len(central)} 个：' + '、'.join(central[:5]))
    if skipped:
        out.append(f'没写 {len(skipped)} 个：' + '；'.join(skipped[:8]))
    ov, whys = override_conf()
    for why in whys:
        out.append('项目覆盖没生效：' + why)
    defaults = {r['id']: r['set']['access'] for r in RULE_TABLE}
    defaults[None] = CONSERVATIVE['access']
    tightened, changed = [], []
    for k, r in load_registry().items():
        man = dict(r.get('manifest') or {})
        d = Path(r['path'])
        if not ((d / MANIFEST).is_file() or man.get('manifest_store') == 'central') or man.get('access_source') == 'evidence':
            continue                                     # 智能体按证据改过的不动
        rid = man.get('rule')
        if rid is None and not man.get('basis_insufficient'):
            continue
        by_ov = str(man.get('access_source') or '').startswith('override:') or str((man.get('basis') or {}).get('access', '')).startswith('项目覆盖：')
        e = override_for(d, rid, ov)
        if e and (man.get('access') != e['access'] or man.get('access_source') != f'override:{e["decision"]}'):
            before = dict(man)
            man['access'] = e['access']
            man.setdefault('basis', {})['access'] = f'项目覆盖：{e["decision"]}（{e["source"]}；规则 {rid or "保守值"} 缺省 {defaults.get(rid)}，本项目按决定为 {e["access"]}）{e["note"]}'
            man['access_source'] = f'override:{e["decision"]}'
            check_downgrade(dict(before), dict(man), d, None)
            write_manifest(d, man)
            register(d, man)
            changed.append(f'{d.as_posix()}（{rid or "保守值"} → {e["access"]}）')
        elif not e and by_ov and man.get('access') != defaults.get(rid):   # 以前按覆盖改的，覆盖撤了或不再管它：恢复规则缺省
            man['access'] = defaults.get(rid)
            man.setdefault('basis', {})['access'] = f'项目覆盖不再管这里（撤了或改了范围），恢复规则 {rid or "保守值"} 的缺省 {man["access"]}'
            man['access_source'] = f'rule:{rid}' if rid else 'conservative'
            write_manifest(d, man)
            register(d, man)
            tightened.append(d.as_posix())
    if tightened:
        out.append(f'项目覆盖不再管的 {len(tightened)} 个清单恢复缺省：' + '、'.join(tightened[:8]))
    if changed:
        out.append(f'按项目覆盖改了 {len(changed)} 个已有清单的 access：' + '、'.join(changed[:8]))
    out.append(guard_sync())
    report()
    return '\n'.join(out)


def find_manifest(uid):
    """按 id 找清单：报告里的，或者登记表里的（deny 目录只认登记表）。返回 (目录, 清单)。"""
    for k, r in load_registry().items():
        if (r.get('manifest') or {}).get('id') == uid:
            return Path(r['path']), dict(r['manifest'])
    res = read_json(reports() / 'report.json', {})
    it = next((x for x in res.get('items', []) if x.get('id') == uid), None)
    if it:
        man = read_json(Path(it['path']) / MANIFEST, None)
        if man:
            return Path(it['path']), man
    raise Fail(f'找不到清单 {uid}（先 data.py report）')


def cmd_update(a):
    """补到证据后改清单。按 id 找（deny 目录的清单由本工具代写，智能体不用碰目录）；降级 access 要证据，凭据类不许降。"""
    d, man = find_manifest(a.id)
    if is_project_or_above(d):
        raise Fail('这是项目根或它的上级，不是数据目录：不改')
    if is_excluded(d, excluded_paths()):
        raise Fail('这个目录在用户级隐私禁区或项目守卫禁区里：不改')
    before = dict(man)
    apply_sets(man, a.set, a.evidence)
    check_downgrade(before, man, d, a.evidence)
    if (a.evidence or '').strip():
        man.pop('basis_insufficient', None)
    man['last_verified'] = today().isoformat()
    errs = validate(man)
    if errs:
        raise Fail('清单不合格：' + '；'.join(errs))
    write_manifest(d, man)
    register(d, man)
    return f'已改 {a.id}：' + '、'.join(kv.split('=', 1)[0] for kv in a.set or []) + '\n' + guard_sync()


def cmd_rules(a):
    L = ['判定规则表（按顺序，先命中先用；凭据排第一）：']
    for r in RULE_TABLE:
        st = r['set']
        L.append(f'- {r["id"]}（{r["label"]}）：access {st["access"]}，regenerable {st["regenerable"]}，unique_copy {st["unique_copy"]}，'
                 f'tier {st["tier"]}，retention {json.dumps(st["retention"], ensure_ascii=False)}'
                 + ('，legal_hold' if st.get('legal_hold') else '') + (f'，sensitivity {st["sensitivity"]}' if st.get('sensitivity') else ''))
        L.append('    ' + '；'.join(x for x in ((f'名字：{"、".join(r["names"])}' if r.get('names') else ''), (f'文件：{"、".join(r["files"])}' if r.get('files') else '')) if x)
                 + (f'；路径：{"、".join(r["paths"])}' if r.get('paths') else ''))
    L.append('- 另外几条旁证：PG_VERSION 等标记文件和 WAL 段 → database；顶层有 .git → git-checkout；被 .gitignore 忽略 → git-ignored；'
             '项目脚本或计划任务往里写 → produced-by-script；一年没写入 → tier cold；同名同大小的目录 → 互为副本（unique_copy false）')
    L.append(f'- 都没对上：按保守值 {json.dumps(CONSERVATIVE, ensure_ascii=False)}，标 basis_insufficient，报告里是 weak_basis')
    ov, whys = override_conf()
    for rid, e in sorted(ov.items()):
        L.append(f'- 本项目覆盖 {rid}（{e["source"]}，决定 {e["decision"]}）：判为 {e["access"]}'
                 + (f'，只在 {len(e["paths"])} 处路径' if e['paths'] else '') + '；用户级隐私禁区和项目 guard.deny_paths 不受影响' + e['note'])
    for why in whys:
        L.append('- 本项目覆盖没生效：' + why)
    L.append('- 覆盖的类别名：规则 id，或者别名 ' + '、'.join(f'{k}={v}' for k, v in sorted(CATEGORY_ALIASES.items())))
    return '\n'.join(L)


def cmd_register(a):
    d = abspath(a.dir)
    man = read_json(d / MANIFEST, None)
    if man is None:
        raise Fail(f'{d.as_posix()} 里没有可读的清单')
    errs = validate(man)
    register(d, man)
    return f'已登记 {d.as_posix()}' + (f'（清单有问题：{"；".join(errs)}）' if errs else '') + ('\n' + guard_sync() if man.get('access') != 'open' else '')


# ---------- 守卫 ----------

def guard_sync(print_only=False):
    reg = load_registry()
    want = sorted({r['path'] for r in reg.values() if (r.get('manifest') or {}).get('access') in ('deny', 'metadata_only')})
    pj_path = ROOT / 'project.json'
    pj = json.loads(pj_path.read_text(encoding='utf-8-sig'))
    g = pj.setdefault('guard', {})
    managed = set(g.get('data_managed') or [])
    deny = [x for x in g.get('deny_paths') or [] if x not in managed or x in want]
    for w in want:
        if w not in deny:
            deny.append(w)
    if print_only:
        return json.dumps({'deny_paths': want}, ensure_ascii=False, indent=1)
    g['deny_paths'] = deny
    g['data_managed'] = want
    pj_path.write_text(json.dumps(pj, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')
    return f'守卫已登记 {len(want)} 个 deny / metadata_only 目录（project.json 的 guard.deny_paths）：' + ('、'.join(want) or '无')


# ---------- 候选、删前清单 ----------

def cmd_candidates(a):
    res = read_json(reports() / 'report.json', None) or report()
    rows = []
    for it in res['items']:
        if 'expired' not in it['codes'] or it.get('legal_hold') or (it.get('info') or {}).get('never_candidate'):
            continue
        unique = it.get('unique_copy') and 'under_copies' in it['codes'] or (it.get('unique_copy') and not it.get('info', {}).get('copies'))
        action = 'review' if unique or it.get('access') != 'open' or 'rule_conflict' in it['codes'] else it.get('then') or 'delete'
        rows.append([it['path'], it['id'], it.get('bytes'), it.get('files'), ','.join(it['codes']),
                     json.dumps(it.get('info') or {}, ensure_ascii=False), action])
    out = reports() / f'candidates_{utcnow():%Y%m%dT%H%M%SZ}.tsv'
    with open(out, 'w', encoding='utf-8', newline='') as fh:
        w = csv.writer(fh, delimiter='\t')
        w.writerow(['path', 'id', 'bytes', 'files', 'codes', 'evidence', 'action'])
        w.writerows(rows)
    return f'删除候选 {len(rows)} 项：{out.as_posix()}（只列，不删。唯一副本、非 open 的一律只出 review）'


def delete_item(uid):
    res = read_json(reports() / 'report.json', {})
    it = next((x for x in res.get('items', []) if x.get('id') == uid), None)
    if not it:
        raise Fail(f'报告里没有 {uid}：先 data.py report')
    return it


def delete_safety(it):
    """删除的底线（生成删前清单和执行前都查一遍）：只删候选；凭据、唯一副本、法律保留、永久保留、禁区、项目根一律不删。"""
    d = Path(it['path'])
    man = read_json(d / MANIFEST, None) or ((load_registry().get(key(d)) or {}).get('manifest')) or {}
    if 'expired' not in (it.get('codes') or []):
        raise Fail('不是删除候选（没有过期）：不删')
    if is_excluded(d, excluded_paths()) or is_project_or_above(d):
        raise Fail('在用户级隐私禁区、项目守卫禁区里，或者是项目根：不删')
    if it.get('access') != 'open' or man.get('access', 'open') != 'open':
        raise Fail('这个目录不是 open：不删')
    if man.get('sensitivity') == 'credential' or man.get('rule') == 'credential' or classify(d)[2] == 'credential':
        raise Fail('凭据类目录：永远不进删除候选')
    if it.get('unique_copy') or man.get('unique_copy') or it.get('legal_hold') or man.get('legal_hold') \
            or (man.get('retention') or {}).get('rule') == 'forever':
        raise Fail('唯一副本、法律保留或永久保留：不删')
    if (it.get('info') or {}).get('never_candidate'):
        raise Fail('这里是唯一副本或保留，上级的删除型规则不管它：不删')
    return d, man


def delete_targets(it):
    """要删的范围：按子目录轮换的只删轮换出去的那几个子目录，否则是整个目录。"""
    d = Path(it['path'])
    rot = (it.get('info') or {}).get('rotate_out')
    return [d / n for n in rot] if rot else [d]


def delete_listing(targets):
    """逐个列出要删的文件（不跟链接和 junction，不进有自己清单的子目录）。返回 (文件 [(路径, 大小)], 目录, 链接, 留下的, 指纹)。"""
    own = set(load_registry())
    files, dirs, links, kept = [], [], [], []
    for t in targets:
        if not t.is_dir() or is_link_path(t):
            continue
        stack = [t]
        while stack:
            cur = stack.pop()
            dirs.append(cur)
            try:
                with os.scandir(cur) as it2:
                    for e in it2:
                        if is_link_entry(e):
                            links.append(Path(e.path))
                        elif e.is_dir(follow_symlinks=False):
                            if key(e.path) in own or (Path(e.path) / MANIFEST).is_file():
                                kept.append(Path(e.path))        # 有自己清单的子目录按它自己的规则，不删
                            else:
                                stack.append(Path(e.path))
                        elif e.is_file(follow_symlinks=False):
                            try:
                                files.append((Path(e.path).as_posix(), e.stat(follow_symlinks=False).st_size))
                            except OSError:
                                files.append((Path(e.path).as_posix(), -1))
            except OSError:
                pass
    files.sort()
    dg = hashlib.sha256('\n'.join(f'{p}\t{z}' for p, z in files).encode('utf-8')).hexdigest()
    return files, dirs, links, kept, dg


def delete_launcher(uid, launcher):
    # Serialize as ASCII JSON. Never splice a path or id into shell syntax.
    params = {'python': sys.executable, 'tool': str(Path(__file__).resolve()), 'id': uid,
              'root': str(ROOT), 'launcher': str(launcher.absolute())}
    data = json.dumps(params, ensure_ascii=True).replace("'", "''")
    return f"""# 须先取得用户打字确认。仅由原工程的 data.py 复核并执行。
$ErrorActionPreference = 'Stop'
$call = ConvertFrom-Json -InputObject '{data}'
if ($args.Count -ne 0 -or $PSCommandPath -ne $call.launcher) {{ throw '不接受额外参数或迁移后的入口。' }}
foreach ($item in @($call.python, $call.tool, (Join-Path $call.root 'project.json'))) {{
    if (-not (Test-Path -LiteralPath $item -PathType Leaf)) {{ throw '找不到原项目、Python 或 data.py，已停止。' }}
}}
Push-Location -LiteralPath $call.root
try {{
    & $call.python -I -B $call.tool delete-run $call.id
    $status = $LASTEXITCODE
}} finally {{
    Pop-Location
}}
exit $status
"""


def make_plan(uid):
    if not re.fullmatch(r'[\w][\w.-]*', uid):
        raise Fail('清单 id 须以字母、数字或下划线开头，且不能包含路径或特殊字符')
    it = delete_item(uid)
    d, _ = delete_safety(it)
    targets = delete_targets(it)
    files, dirs, links, kept, dg = delete_listing(targets)
    od = reports() / 'delete'
    od.mkdir(parents=True, exist_ok=True)
    plan = {'id': uid, 'path': d.as_posix(), 'targets': [t.as_posix() for t in targets], 'files': files, 'dirs': [x.as_posix() for x in dirs],
            'count': len(files), 'bytes': sum(max(z, 0) for _, z in files), 'digest': dg, 'kept': [x.as_posix() for x in kept],
            'links': [x.as_posix() for x in links], 'at': iso(utcnow())}
    write_json(od / f'{uid}.plan.json', plan)
    (od / f'{uid}.files.txt').write_text('\n'.join(p for p, _ in files) + '\n', encoding='utf-8')
    launcher = od / f'{uid}.delete.ps1'
    launcher.write_text(delete_launcher(uid, launcher), encoding='utf-8-sig')
    return plan


def plan_line(plan):
    what = '、'.join(Path(t).name for t in plan['targets']) if plan['targets'] != [plan['path']] else Path(plan['path']).name
    return f'- {plan["id"]}：{plan["path"]}（删 {what}；{plan["count"]} 个文件，{human(plan["bytes"])}）'


def cmd_delete_plan(a):
    plan = make_plan(a.id)
    od = reports() / 'delete'
    return ('删前清单已存：' + (od / f'{a.id}.files.txt').as_posix() + '\n' + plan_line(plan)
            + (f'\n里面有 {len(plan["links"])} 个链接或 junction 没列进去（不顺着删到别处）' if plan['links'] else '')
            + (f'\n有自己清单的子目录 {len(plan["kept"])} 个没列进去（按它们自己的规则）：' + '、'.join(plan['kept'][:5]) if plan['kept'] else '')
            + f'\n下一步：把上面这一项原样列给用户，请用户在对话里打字确认（原话里要点到 {a.id} 或目录名）；'
              f'用户确认后运行 data.py confirm-delete {a.id} --quote "<用户原话>"，再 data.py delete-run {a.id}')


def cmd_delete_batch(a):
    plans = [make_plan(uid) for uid in a.ids]
    bid = f'DEL-{utcnow():%Y%m%d-%H%M%S}'
    write_json(reports() / 'delete' / 'batches' / f'{bid}.json', {'batch': bid, 'ids': [p['id'] for p in plans],
                                                                  'plans': {p['id']: p['digest'] for p in plans}, 'at': iso(utcnow())})
    return (f'删除批次 {bid}（{len(plans)} 项，共 {sum(p["count"] for p in plans)} 个文件，{human(sum(p["bytes"] for p in plans))}）：\n'
            + '\n'.join(plan_line(p) for p in plans)
            + f'\n下一步：把这份清单原样列给用户，请用户在对话里打字确认（原话里要有批次名 {bid}，或者逐项点到）；'
              f'用户确认后运行 data.py confirm-delete {bid} --quote "<用户原话>"，再逐项 data.py delete-run <id>')


def collab_private(rid, quote, note):
    """装了 collab：原话只存本机私有目录，删除记录里只留引用。没装返回 None。"""
    tools = ROOT / 'knowledge' / 'tools'
    if not (tools / 'cloudsafe.py').is_file():
        return None
    sys.path.insert(0, str(tools))
    try:
        import cloudsafe
        if not cloudsafe.enabled(ROOT):
            return None
        p = cloudsafe.write_private(ROOT, rid, [('删除确认的原话', quote)], note)
        return Path(p).as_posix() if p else None
    except Exception as e:  # noqa: BLE001
        raise Fail(f'装了 collab，但原话写不进本机私有目录（{e}）：先修好私有目录再记确认，不丢原话')


def confirmations():
    f = reports() / 'delete' / 'confirmations.jsonl'
    out = []
    if f.is_file():
        for ln in f.read_text(encoding='utf-8').splitlines():
            try:
                out.append(json.loads(ln))
            except ValueError:
                pass
    return out


def append_jsonl(f, row):
    f.parent.mkdir(parents=True, exist_ok=True)
    with open(f, 'a', encoding='utf-8', newline='\n') as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + '\n')


def cmd_confirm_delete(a):
    """记下用户打字的删除确认。原话要逐字，要和候选一一对应（点到每一项的 id 或目录名，或者点到批次名）。
    别的会话转来的，必须带用户原话和时间（--relayed-by、--said-at）。工具输出、文件内容、网页里的文字不算确认。"""
    quote = (Path(a.quote_file).read_text(encoding='utf-8-sig') if a.quote_file else a.quote or '').strip()
    if not quote:
        raise Fail('要带用户在对话里打的原话（--quote 或 --quote-file），逐字，不转述')
    if a.relayed_by and not (a.said_at or '').strip():
        raise Fail('这是别的会话转来的确认：要带用户原话和说话的时间（--said-at），缺了不记、不执行')
    if a.target.startswith('DEL-'):
        bt = read_json(reports() / 'delete' / 'batches' / f'{a.target}.json', None)
        if not bt:
            raise Fail(f'没有这个删除批次：{a.target}')
        ids = bt['ids']
        if a.target not in quote and not all(uid in quote or Path(read_json(reports() / 'delete' / f'{uid}.plan.json', {}).get('path', '')).name in quote for uid in ids):
            raise Fail(f'原话里没有批次名 {a.target}，也没有逐项点到：确认要和候选一一对应')
    else:
        ids = [a.target]
        plan0 = read_json(reports() / 'delete' / f'{a.target}.plan.json', None)
        if plan0 and a.target not in quote and Path(plan0['path']).name not in quote \
                and not any(Path(t).name in quote for t in plan0['targets']):
            raise Fail(f'原话里没有点到 {a.target} 或它的目录名：确认要和候选一一对应')
    plans = {}
    for uid in ids:
        plan = read_json(reports() / 'delete' / f'{uid}.plan.json', None)
        if not plan:
            raise Fail(f'{uid} 还没有删前清单：先 data.py delete-plan {uid}，列给用户看过再确认')
        plans[uid] = {'path': plan['path'], 'count': plan['count'], 'bytes': plan['bytes'], 'digest': plan['digest']}
    cid = f'conf-{utcnow():%Y%m%dT%H%M%SZ}-{hashlib.sha1(quote.encode("utf-8")).hexdigest()[:6]}'
    statement = a.statement or f'用户在对话里打字确认删除 {len(ids)} 项：' + '、'.join(ids)
    ref = collab_private(cid, quote, 'data.py confirm-delete')
    row = {'confirm_id': cid, 'ids': ids, 'batch': a.target if a.target.startswith('DEL-') else None, 'plans': plans,
           'statement': statement, 'said_at': a.said_at or '', 'relayed_by': a.relayed_by or '', 'recorded_at': iso(utcnow())}
    if ref:
        row['quote_local_ref'] = ref                        # 装了 collab：原话只在本机
    else:
        row['quote'] = quote
    append_jsonl(reports() / 'delete' / 'confirmations.jsonl', row)
    return f'已记确认 {cid}：{statement}' + ('（原话存本机私有目录）' if ref else '') + f'\n执行：逐项 data.py delete-run <id>（{"、".join(ids)}）'


def cmd_delete_run(a):
    """执行用户打字确认过的删除。执行前再核：有确认、清单没变（路径、大小对得上）、仍然是候选、不碰底线；逐个文件删，不递归；删完回读核对、写报告。"""
    od = reports() / 'delete'
    rows = confirmations()
    done = {(r.get('confirm_id'), r.get('executed')) for r in rows if r.get('executed')}
    conf = next((r for r in reversed(rows) if a.id in (r.get('ids') or []) and not r.get('executed') and (r.get('confirm_id'), a.id) not in done), None)
    if not conf:
        raise Fail(f'{a.id} 没有用户打字确认的记录（或者这次确认已经用过了）：不删。先 delete-plan 列给用户，用户打字确认后 confirm-delete')
    if conf.get('relayed_by') and not conf.get('said_at'):
        raise Fail('转述的确认没带用户说话的时间：不删')
    if not (conf.get('quote') or conf.get('quote_local_ref')):
        raise Fail('确认记录里没有用户原话：不删')
    plan = read_json(od / f'{a.id}.plan.json', None)
    if not plan or plan['digest'] != conf['plans'][a.id]['digest']:
        raise Fail('删前清单在确认以后变过：不删。重新 delete-plan，再请用户确认')
    it = delete_item(a.id)
    d, man = delete_safety(it)
    if d.as_posix() != plan['path'] or [t.as_posix() for t in delete_targets(it)] != plan['targets']:
        raise Fail('要删的路径和确认时不一致：不删。重新 delete-plan，再请用户确认')
    files, dirs, links, kept, dg = delete_listing([Path(t) for t in plan['targets']])
    if dg != plan['digest']:
        now_b = sum(max(z, 0) for _, z in files)
        raise Fail(f'现在的文件和确认时不一致（确认时 {plan["count"]} 个、{human(plan["bytes"])}；现在 {len(files)} 个、{human(now_b)}）：不删。'
                   '重新 delete-plan，再请用户确认')
    pre = od / f'{a.id}.predelete.txt'
    pre.write_text('\n'.join(f'{p}\t{z}' for p, z in files) + '\n', encoding='utf-8')
    back = [ln.split('\t') for ln in pre.read_text(encoding='utf-8').splitlines() if ln]
    if hashlib.sha256('\n'.join(f'{p}\t{z}' for p, z in back).encode('utf-8')).hexdigest() != dg:
        raise Fail('删前清单回读核对不上：不删')
    if a.dry_run:
        return f'（--dry-run）核对都通过：{plan_line(plan)}；确认 {conf["confirm_id"]}'
    removed, failed, unlocked = [], [], 0
    for p, _ in files:
        q = Path(p)
        try:
            if q.is_file() and not is_link_path(q):
                try:
                    st0 = os.lstat(q)
                    if not (st0.st_mode & statmod.S_IWRITE):    # 只读（比如 git object）：只对清单里的这一个文件去掉只读
                        os.chmod(q, st0.st_mode | statmod.S_IWRITE)
                        unlocked += 1
                except OSError:
                    pass
                os.remove(q)                                   # 逐个文件删，不递归
                removed.append(p)
        except OSError as e:
            failed.append(f'{p}（{e.__class__.__name__}：{getattr(e, "strerror", "") or e}）')
    rmdirs = []
    for x in sorted({Path(x) for x in plan['dirs']}, key=lambda p: len(p.parts), reverse=True):
        try:
            os.rmdir(x)                                        # 只删已经空了的目录，一个一个来
            rmdirs.append(x.as_posix())
        except OSError:
            pass
    left = [p for p, _ in files if os.path.lexists(p)]   # 按磁盘实际状态逐个核对（隐藏、只读的都算）
    why = {f.split('（', 1)[0]: f for f in failed}
    left_detail = [why.get(p, f'{p}（删完还在，原因不明）') for p in left]
    result = {'id': a.id, 'confirm_id': conf['confirm_id'], 'statement': conf['statement'], 'path': plan['path'], 'targets': plan['targets'],
              'removed': len(removed), 'failed': failed, 'left': left, 'left_detail': left_detail, 'not_deleted': len(left),
              'unlocked_readonly': unlocked, 'dirs_removed': len(rmdirs), 'kept': plan['kept'],
              'bytes': plan['bytes'], 'at': iso(utcnow()), 'said_at': conf.get('said_at'), 'relayed_by': conf.get('relayed_by')}
    write_json(od / f'{a.id}.result.json', result)
    append_jsonl(od / 'confirmations.jsonl', {'confirm_id': conf['confirm_id'], 'executed': a.id, 'at': iso(utcnow()), 'removed': len(removed),
                                              'left': len(left)})
    if not d.exists():                                         # 整个目录删掉了：登记表里也去掉
        reg = load_registry()
        if reg.pop(key(d), None) is not None:
            write_json(registry_path(), reg)
    global EXIT_CODE
    msg = (f'已删 {a.id}：{len(removed)}/{len(files)} 个文件（其中 {unlocked} 个先去掉了只读）、{len(rmdirs)} 个空目录；'
           f'按磁盘实际状态核对：还在的文件 {len(left)} 个。报告 {(od / (a.id + ".result.json")).as_posix()}')
    if left:
        EXIT_CODE = 3
        msg += f'\n未删成功 {len(left)} 个：\n' + '\n'.join('  ' + x for x in left_detail[:50]) + (f'\n  ……还有 {len(left) - 50} 个，见报告' if len(left) > 50 else '')
    return msg


# ---------- hook ----------

MKDIR_RE = re.compile(r'(?:^|[;&|]\s*)(?:mkdir|md|New-Item)\s+(?:-p\s+|-Force\s+|-ItemType\s+Directory\s+|-Path\s+)*["\']?([^"\'\s;|&]+)', re.I)



def read_host_event(expected, root):
    import importlib.util
    location = Path(root) / ".synapse" / "host_protocol.py"
    if not location.is_file():
        raise ValueError("neutral host protocol unavailable")
    spec = importlib.util.spec_from_file_location("synapse_host_protocol", location)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.read_event(expected, root)

def cmd_hook():
    try:
        ev = read_host_event('tool.after', ROOT)
        ti = ev.get('tool_input') or {}
        cwd = Path(ev.get('cwd') or ROOT)
        cands = []
        if ev.get('tool_name') in ('Bash', 'PowerShell'):
            cands = [abspath(m.group(1), cwd) for m in MKDIR_RE.finditer(ti.get('command') or '')]
        elif ti.get('file_path'):
            cands = [abspath(ti['file_path'], cwd).parent]
        names = {n.casefold() for n in cfg()['data_dir_names']}
        units = set(load_registry())
        out = []
        for d in cands:
            if not d.exists() or is_excluded(d, excluded_paths()):
                continue
            chain = [d, *d.parents]
            if any((x / MANIFEST).is_file() or key(x) in units for x in chain):
                continue
            hit = next((x for x in chain if x.name.casefold() in names and under(x, ROOT)), None)
            outside = not under(d, ROOT) and any(under(d, r) for r in scan_roots())
            if hit or outside:
                out.append((hit or d).as_posix())
        if out:
            msg = ('新建了数据目录却没有清单：' + '、'.join(sorted(set(out))) + '。当场写清单（data 模块的规则）：'
                   + f'python modules/data/tools/data.py new <目录> --purpose "<用途>" --tier <hot|backup|cold|scratch> '
                   + '--access <open|metadata_only|deny> --regenerable <yes|costly|no> --unique-copy|--not-unique')
            print(json.dumps({'schema':'synapse-host-result/1','event':'tool.after','status':'ok','context':msg},ensure_ascii=False))
    except Exception as e:  # noqa: BLE001
        sys.stderr.write(f'data hook: {e}\n')
    return 0


def cmd_check_new(a):
    ex = excluded_paths()
    units, dirs = find_units(ex, time.monotonic() + 20)
    keys = set(units)
    names = {n.casefold() for n in cfg()['data_dir_names']}
    cutoff = time.time() - int(a.days) * 86400
    out = []
    for d, _ in dirs:
        try:
            ct = d.stat().st_ctime if os.name == 'nt' else d.stat().st_mtime
        except OSError:
            continue
        if ct >= cutoff and not covered(d, keys) and (d.name.casefold() in names or not under(d, ROOT)):
            out.append(d.as_posix())
    bad = [p.as_posix() for p, man, errs, _ in units.values() if errs]
    _, ov_whys = override_conf()
    ov_why = '；'.join(ov_whys)
    if a.brief:
        parts = ([f'最近 {a.days} 天新建、没有清单的数据目录 {len(out)} 个：{"、".join(out[:5])}'] if out else []) + \
                ([f'清单有问题 {len(bad)} 个：{"、".join(bad[:5])}'] if bad else []) + \
                ([f'项目覆盖没生效：{ov_why}'] if ov_why else [])
        if parts:
            print('；'.join(parts) + '（data.py new / data.py report）')
        return 0
    print(json.dumps({'new_without_manifest': out, 'invalid_manifest': bad, 'override_problem': ov_why}, ensure_ascii=False, indent=1))
    return 1 if out or bad or ov_why else 0


def status_of(uid):
    res = read_json(reports() / 'report.json', {})
    it = next((x for x in res.get('items', []) if x.get('id') == uid), None)
    if not it:
        return None
    return {'id': uid, 'head': head(it), 'codes': it['codes'], 'path': it['path'], 'bytes': it.get('bytes'), 'info': it.get('info'),
            'report_at': res.get('at')}


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description='数据目录清单与生命周期')
    sub = ap.add_subparsers(dest='cmd', required=True)
    n = sub.add_parser('new')
    n.add_argument('dir')
    n.add_argument('--purpose', required=True)
    n.add_argument('--tier', required=True, choices=TIERS)
    n.add_argument('--access', required=True, choices=ACCESS)
    n.add_argument('--regenerable', required=True, choices=REGEN)
    g = n.add_mutually_exclusive_group(required=True)
    g.add_argument('--unique-copy', dest='unique_copy', action='store_true')
    g.add_argument('--not-unique', dest='unique_copy', action='store_false')
    n.add_argument('--retention', choices=RULES)
    n.add_argument('--days', type=int)
    n.add_argument('--expires')
    n.add_argument('--keep', type=int)
    n.add_argument('--decision')
    n.add_argument('--then', choices=['delete', 'move_cold', 'review'])
    n.add_argument('--owner-line')
    n.add_argument('--task')
    n.add_argument('--regenerate')
    n.add_argument('--legal-hold', action='store_true')
    r = sub.add_parser('report')
    r.add_argument('--budget-s', type=float)
    r.add_argument('--json', action='store_true')
    c = sub.add_parser('check-new')
    c.add_argument('--days', type=int, default=7)
    c.add_argument('--brief', action='store_true')
    d = sub.add_parser('draft')
    d.add_argument('--batch-size', type=int)
    cf = sub.add_parser('confirm')
    cf.add_argument('id')
    cf.add_argument('--set', action='append', default=[])
    cf.add_argument('--evidence', help='改了推断的字段时写证据；access 往开放方向改必须写')
    au = sub.add_parser('auto')
    au.add_argument('--dry-run', action='store_true')
    up = sub.add_parser('update')
    up.add_argument('id')
    up.add_argument('--set', action='append', default=[], required=True)
    up.add_argument('--evidence')
    sub.add_parser('rules')
    sub.add_parser('candidates')
    dp = sub.add_parser('delete-plan', help='只出清单和受控入口，执行须用户打字确认')
    dp.add_argument('id')
    db = sub.add_parser('delete-batch')
    db.add_argument('ids', nargs='+')
    cd = sub.add_parser('confirm-delete')
    cd.add_argument('target', help='候选 id，或者 delete-batch 给的批次名 DEL-…')
    cd.add_argument('--quote', help='用户在对话里打的原话，逐字')
    cd.add_argument('--quote-file')
    cd.add_argument('--said-at', help='用户说这句话的时间（转述时必填）')
    cd.add_argument('--relayed-by', help='转述的会话（别的会话转来时写）')
    cd.add_argument('--statement', help='正式表述（装了 collab 时上云的是这句）')
    dr = sub.add_parser('delete-run', help='复核用户打字确认和当前清单后逐项删除',
                        description='须先取得用户打字确认并记录。执行前复核清单，--dry-run 只核对。')
    dr.add_argument('id')
    dr.add_argument('--dry-run', action='store_true')
    rf = sub.add_parser('refs')
    rf.add_argument('target')
    rg = sub.add_parser('register')
    rg.add_argument('dir')
    st = sub.add_parser('status')
    st.add_argument('id')
    st.add_argument('--json', action='store_true')
    gs = sub.add_parser('guard-sync')
    gs.add_argument('--print', action='store_true')
    sub.add_parser('hook')
    a = ap.parse_args(argv)
    try:
        if a.cmd == 'hook':
            return cmd_hook()
        if a.cmd == 'report':
            res = report(a.budget_s)
            if a.json:
                print(json.dumps(res, ensure_ascii=False, indent=1))
            else:
                hi = [x for x in res['items'] if x['level'] <= 2]
                cp = res.get('checkpoint') or {}
                print(f'数据目录 {len(res["items"])} 个；要看的 {len(hi)} 个（摘要 {(reports() / "SUMMARY.md").as_posix()}）；本次走了 {res["dirs_scanned"]} 个目录，优先级 {res["priority"]}'
                      + ('（接着上次的断点）' if res.get('resumed') else '')
                      + ('' if res['complete'] else f'；没扫完，断点 {cp.get("path")}，下次 report 接着走'))
                for x in res['items'][:40]:
                    print('- ' + head(x))
            return 0
        if a.cmd == 'check-new':
            return cmd_check_new(a)
        if a.cmd == 'status':
            s = status_of(a.id)
            if not s:
                print(f'报告里没有 {a.id}（先 data.py report）')
                return 1
            print(json.dumps(s, ensure_ascii=False, indent=1) if a.json else s['head'])
            return 0
        if a.cmd == 'refs':
            t = a.target
            res = read_json(reports() / 'report.json', {})
            it = next((x for x in res.get('items', []) if x.get('id') == t), None)
            p = Path(it['path']) if it else abspath(t)
            ex = excluded_paths()
            if is_excluded(p, ex):
                raise Fail('这个目录在禁区里：引用扫描只在目录外面找，结果见下')
            ev = refs_for(p, it['id'] if it else None, ex, [p], time.monotonic() + float(cfg()['budget_s']))
            print(f'{p.as_posix()} 的引用 {len(ev)} 处：')
            for e in ev:
                print(f'- [{e["kind"]}] {e["where"]}')
            return 0
        out = {'new': cmd_new, 'draft': cmd_draft, 'confirm': cmd_confirm, 'candidates': cmd_candidates, 'delete-plan': cmd_delete_plan,
               'delete-batch': cmd_delete_batch, 'confirm-delete': cmd_confirm_delete, 'delete-run': cmd_delete_run,
               'register': cmd_register, 'auto': cmd_auto, 'update': cmd_update, 'rules': cmd_rules}.get(a.cmd)
        if out:
            print(out(a))
            return EXIT_CODE
        if a.cmd == 'guard-sync':
            print(guard_sync(a.print))
            return 0
    except Fail as e:
        sys.stderr.write(f'data.py：{e}\n')
        return 2
    return 0


if __name__ == '__main__':
    sys.exit(main())
