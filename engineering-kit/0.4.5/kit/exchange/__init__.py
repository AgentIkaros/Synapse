"""Optional synthetic, single-host, single-writer project exchange."""
import json
import re
import stat
import time
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from uuid import uuid4


def _identity(path, directory=True):
    for part in (*reversed(path.parents), path):
        info = part.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError("linked path")
        if part != path or directory:
            if not stat.S_ISDIR(info.st_mode):
                raise ValueError("expected directory")
        elif not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError("expected standalone file")
    # On Windows lstat can omit the file identity.
    info = path.stat()
    if not info.st_ino:
        raise ValueError("missing identity")
    return info.st_dev, info.st_ino


@dataclass
class _Project:
    root: Path
    identity: tuple
    version: int = 0
    digest: bytes = b""
    online: bool = True


@dataclass(frozen=True)
class _Grant:
    source: str
    target: str
    version: int
    until: int


class Exchange:
    """All mutating methods are for the trusted host only."""

    def __init__(self, *, clock=time.time):
        self._clock = clock
        self._projects = {}
        self._names = set()
        self._links = {}
        self._used = set()

    def _new_id(self):
        key = uuid4().hex
        if key in self._used:
            raise ValueError("id collision")
        self._used.add(key)
        return key

    def register(self, name, root):
        if type(name) is not str or not re.fullmatch("[A-Za-z][A-Za-z0-9_-]{0,31}", name):
            raise ValueError("invalid alias")
        root = Path(root)
        if not root.is_absolute() or ".." in root.parts or root.anchor.startswith(("\\\\", "//")):
            raise ValueError("local absolute root required")
        identity = _identity(root)
        if (name.lower() in self._names or any(root.iterdir()) or
                any(identity == p.identity or root in p.root.parents or p.root in root.parents
                    for p in self._projects.values())):
            raise ValueError("duplicate, nested or nonempty root")
        key = self._new_id()
        self._names.add(name.lower())
        self._projects[key] = _Project(root, identity)
        return key

    def disconnect(self, project):
        self._projects[project].online = False
        self._links = {k: v for k, v in self._links.items()
                       if project not in (v[0].source, v[0].target)}

    def _check(self, key):
        p = self._projects[key]
        try:
            if p.online and _identity(p.root) == p.identity:
                return p
        except (OSError, ValueError):
            pass
        self.disconnect(key)
        raise ValueError("project unavailable")

    def publish(self, source, *, unit):
        if type(unit) is not str or unit not in ("m", "cm", "mm"):
            raise ValueError("only synthetic length units allowed")
        p = self._check(source)
        version = p.version + 1
        data = json.dumps(dict(source=source, version=version, unit=unit,
                               local_note="synthetic-only", pending=True)).encode()
        with (p.root / f"fact-{version}.json").open("xb") as f:
            f.write(data)
        p.version, p.digest = version, sha256(data).digest()
        return version

    def _current(self, grant):
        p = self._check(grant.source)
        self._check(grant.target)
        if grant.version != p.version or self._clock() >= grant.until:
            return None
        try:
            path = p.root / f"fact-{p.version}.json"
            _identity(path, False)
            with path.open("rb") as f:
                data = f.read(1024)
            if sha256(data).digest() == p.digest:
                return json.loads(data)["unit"]
        except (OSError, ValueError):
            pass
        self.disconnect(grant.source)
        return None

    def share(self, source, target, *, version, until, authorized=False):
        if (authorized is not True or source == target or type(version) is not int or
                version <= 0 or type(until) is not int):
            return None
        grant = _Grant(source, target, version, until)
        try:
            if self._current(grant) is None:
                return None
        except (KeyError, ValueError, TypeError):
            return None
        handle = self._new_id()
        self._links[handle] = (grant, False)
        return handle

    def revoke(self, handle):
        if handle in self._links:
            grant, derived = self._links[handle]
            if derived:
                del self._links[handle]
            else:
                self._links = {k: v for k, v in self._links.items() if v[0] is not grant}

    def derive(self, target, handle):
        if self.read(target, handle) is None or self._links[handle][1]:
            return None
        ref = self._new_id()
        self._links[ref] = (self._links[handle][0], True)
        return ref

    def read(self, target, handle):
        if type(handle) is not str or type(target) is not str or handle not in self._links:
            return None
        grant, derived = self._links[handle]
        if target != grant.target:
            return None
        try:
            unit = self._current(grant)
        except (KeyError, ValueError):
            return None
        if unit is None:
            self._links = {k: v for k, v in self._links.items() if v[0] is not grant}
            return None
        fact = {"mm_per_unit": {"m": 1000, "cm": 10, "mm": 1}[unit]} if derived else {"unit": unit}
        return dict(source=grant.source, version=grant.version, fact=fact, grants_permission=False)
