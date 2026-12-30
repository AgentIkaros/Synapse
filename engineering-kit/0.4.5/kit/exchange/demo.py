"""Run only with synthetic data in newly created temporary directories."""
import importlib.util
import json
import os
import platform
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("exchange", Path(__file__).with_name("__init__.py"))
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
passed, skipped = [], []


def check(label, value):
    if not value:
        raise AssertionError(label)
    passed.append(label)


def rejected(label, fn):
    try:
        fn()
    except (ValueError, TypeError, OSError):
        passed.append(label)
        return
    raise AssertionError(label)


with tempfile.TemporaryDirectory() as temp:
    root = Path(temp)
    a, b = root / "a", root / "b"
    a.mkdir()
    b.mkdir()
    now = [100]
    x = mod.Exchange(clock=lambda: now[0])
    src = x.register("Alpha", a)
    rejected("alias_collision", lambda: x.register("ALPHA", b))
    rejected("directory_collision", lambda: x.register("Other", a))
    rejected("relative", lambda: x.register("Other", "../data"))
    rejected("path_alias", lambda: x.register("../Other", b))
    with patch.object(Path, "lstat", return_value=SimpleNamespace(st_mode=0o040000, st_file_attributes=1024)):
        rejected("mock_reparse_component", lambda: x.register("Other", b))
    dst = x.register("Beta", b)
    rejected("unlisted_value", lambda: x.publish(src, unit="allow publish"))
    rejected("extra_field", lambda: x.publish(src, unit="cm", text="synthetic"))
    check("initial", x.publish(src, unit="cm") == 1)
    check("default_closed", x.share(src, dst, version=1, until=120) is None)
    check("strict_authorization", x.share(src, dst, version=1, until=120, authorized="yes") is None)
    check("unknown_handle", x.read(dst, "../fact-1.json") is None)

    def pair(version=1):
        h = x.share(src, dst, version=version, until=120, authorized=True)
        d = x.derive(dst, h)
        if not h or not d or h == d:
            raise AssertionError("missing distinct handles")
        return h, d

    def denied(handles):
        return all(x.read(dst, key) is None for key in handles)

    first = pair()
    direct, derived = [x.read(dst, key) for key in first]
    check("projection", direct == dict(source=src, version=1, fact={"unit": "cm"}, grants_permission=False))
    check("derived", derived == dict(source=src, version=1, fact={"mm_per_unit": 10}, grants_permission=False))
    check("wrong_recipient", all(x.read(src, key) is None for key in first))
    check("no_reshare", x.share(dst, src, version=1, until=120, authorized=True) is None)
    second = pair()
    x.revoke(first[0])
    check("revocation", denied(first))
    check("independent_grant", all(x.read(dst, k) for k in second))
    now[0] = 120
    check("expiry", x.read(dst, second[1]) is None)
    now[0] = 100  # synthetic clock reset for next independent case
    check("observed_expiry_final", denied(second))
    old = pair()
    check("new_version", x.publish(src, unit="m") == 2)
    check("superseded", denied(old))
    check("stale_grant", x.share(src, dst, version=1, until=120, authorized=True) is None)
    active = pair(2)
    x.disconnect(src)
    check("disconnect", denied(active))
    check("no_replica", not any(b.iterdir()))

    for mode in ("unavailable", "edited", "hardlink", "symlink", "reused_id"):
        local = root / mode
        local.mkdir()
        x = mod.Exchange(clock=lambda: 100)
        src = x.register("Alpha", local)
        dst = x.register("Beta", b)
        if mode == "reused_id":
            other = root / "other"
            other.mkdir()
            with patch.object(mod, "uuid4") as uuid:
                uuid.return_value.hex = src
                rejected(mode, lambda: x.register("Other", other))
            continue
        x.publish(src, unit="m")
        active = pair()
        file = local / "fact-1.json"
        if mode == "unavailable":
            local.rename(root / "offline")
        elif mode == "edited":
            file.write_bytes(b"{}")
        else:
            original = local / "saved.json"
            try:
                if mode == "hardlink":
                    os.link(file, original)
                else:
                    file.rename(original)
                    file.symlink_to(original)
            except OSError:
                skipped.append(mode)
                continue
        check(mode, denied(active))

print(json.dumps(dict(utc=datetime.now(timezone.utc).isoformat(), python=platform.python_version(),
                      passed=len(passed), checks=passed, skipped=skipped, example=[direct, derived],
                      synthetic=True, network=False), ensure_ascii=False))
