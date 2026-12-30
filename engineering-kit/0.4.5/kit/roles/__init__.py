"""Offline role guard. Only the trusted host may call bind/step."""
from dataclasses import asdict, dataclass
from hashlib import sha256
import json
from pathlib import Path
import re
import time
import unicodedata
from typing import Callable

__all__ = ["Context", "Head", "bind", "step", "Stop"]


class Stop(Exception):
    """No action may run. Reconcile with the host before trying again."""


@dataclass(frozen=True)
class Context:
    project: str
    session: str
    task: str
    version: str
    role: str
    actor: str
    writer: str
    authors: tuple[str, ...]


@dataclass(frozen=True)
class Head:
    seq: int
    digest: str


# Atomic compare-and-swap keyed by (project, session) in trusted host storage.
Swap = Callable[[Context, Head | None, Head], bool]
_DUTIES = {
    "coordinator": ("plan", "dispatch", "status", "follow_up", "return_fix", "accept"),
    "executor": ("implement", "test", "report"),
    "planner": ("plan", "report"),
    "reviewer": ("audit", "report"),
}


def _require(condition, reason):
    if not condition:
        raise Stop(reason)


def _check(ctx, host_ok):
    _require(host_ok is True, "host permission required")
    _require(type(ctx) is Context and type(ctx.authors) is tuple and ctx.authors,
             "missing context or authors")
    for key in (ctx.project, ctx.session, ctx.task, ctx.version, ctx.role,
                ctx.actor, ctx.writer, *ctx.authors):
        _require(type(key) is str and re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,63}", key),
                 "use canonical lowercase aliases")
    _require(ctx.role in _DUTIES, "unknown role")
    if ctx.role == "planner":
        _require(ctx.session != ctx.writer and ctx.actor in ctx.authors, "planner must be a separate design author")
    elif ctx.role == "executor":
        _require(ctx.session == ctx.writer and ctx.actor in ctx.authors, "wrong writer")
    else:
        _require(ctx.session != ctx.writer and ctx.actor not in ctx.authors,
                 "author or writer conflict")


def _brief(note, pending):
    _require(type(pending) is tuple and len(pending) <= 24, "invalid pending list")
    for entry in (note, *pending):
        _require(type(entry) is str and 0 < len(entry.strip()) and len(entry) <= 240
                 and entry.isprintable(), "invalid checkpoint")
    _unique(pending)


def _unique(pending):
    keys = {unicodedata.normalize("NFKC", label).strip().casefold() for label in pending}
    _require(len(keys) == len(pending), "duplicate checkpoint label")


def _encode(data):
    return json.dumps(data, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":")).encode("utf-8")


def _path(folder, seq):
    return Path(folder) / f"role-{seq:08d}.json"


def _commit(folder, ctx, prev, data, compare_swap):
    seq = 0 if prev is None else prev.seq + 1
    data.update(seq=seq, previous=prev.digest if prev else None)
    payload = _encode(data)
    new = Head(seq, sha256(payload).hexdigest())
    try:
        with _path(folder, seq).open("xb") as stream:
            stream.write(payload)
        _require(_path(folder, seq).read_bytes() == payload, "readback failed")
    except OSError as exc:
        raise Stop("slot unavailable or already consumed") from exc
    _require(compare_swap(ctx, prev, new) is True, "host head changed")
    return new


def bind(folder, ctx, *, note, pending, expires, host_ok, compare_swap):
    """Host creates a new immutable binding. No overwrite or role change."""
    _check(ctx, host_ok)
    _brief(note, pending)
    _require(type(expires) is int and expires > time.time(), "expired")
    _require(callable(compare_swap), "missing host store")
    try:
        Path(folder).mkdir(exist_ok=False)
    except OSError as exc:
        raise Stop("new directory required") from exc
    data = dict(schema=1, context=asdict(ctx), duties=_DUTIES[ctx.role],
                expires=expires, note=note, pending=pending, action="bind")
    return _commit(folder, ctx, None, data, compare_swap)


def step(folder, ctx, head, action, *, host_ok, compare_swap, target=None,
         note=None, add_pending=(), verified=()):
    """Re-read and claim one host-approved operation. Returns (new Head, record).

    verified is a host-confirmed subset of pending, never inferred from the note.
    An accepted claim does not prove execution, approval, or independent review.
    """
    _check(ctx, host_ok)
    _require(type(head) is Head and type(head.seq) is int and head.seq >= 0
             and callable(compare_swap), "missing trusted head or store")
    try:
        raw = _path(folder, head.seq).read_bytes()
    except OSError as exc:
        raise Stop("missing checkpoint") from exc
    _require(sha256(raw).hexdigest() == head.digest, "checkpoint changed")
    data = json.loads(raw)
    _require(data["schema"] == 1 and data["seq"] == head.seq
             and _encode(data["context"]) == _encode(asdict(ctx))
             and data["duties"] == list(_DUTIES[ctx.role]), "binding mismatch")
    _require(data["expires"] > time.time(), "expired")
    _require(action in ("restore", *_DUTIES[ctx.role]), "outside role")
    if action in ("dispatch", "return_fix"):
        _require(target == ctx.writer, "dispatch to original writer only")
    else:
        _require(target is None, "unexpected target")
    _require(type(verified) is tuple and type(add_pending) is tuple, "invalid update")
    _require(type(data["pending"]) is list, "invalid stored checks")
    # Check the original list before filtering so an ambiguous old record cannot be closed.
    _brief(data["note"], tuple(data["pending"]))
    _brief(data["note"], verified)
    _require(all(item in data["pending"] for item in verified), "unknown check")
    _require(action != "restore" or (note is None and not verified and not add_pending),
             "restore cannot edit")
    _require(not verified or (action == "accept" and note is not None),
             "only host-verified acceptance may close items")
    # Never close and silently reincarnate a label in the same action.
    _brief(data["note"], add_pending)
    _unique(tuple(data["pending"]) + add_pending)
    remaining = tuple(item for item in data["pending"] if item not in verified)
    pending = remaining + add_pending
    note = data["note"] if note is None else note
    _brief(note, pending)
    data.update(note=note, pending=list(pending), action=action, target=target)
    return _commit(folder, ctx, head, data, compare_swap), data
