"""Optional, read-only retrieval over a trusted in-memory synthetic snapshot."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Record:
    id: str
    key: str
    source: str
    parts: tuple[tuple[int, str], ...]
    count: int
    start: int
    scope: str
    end: int | None = None
    state: str = "active"
    parents: tuple[str, ...] = ()
    pending: bool = False


@dataclass(frozen=True)
class Result:
    status: str
    text: str = ""
    citations: tuple[str, ...] = ()
    pending: bool = False

    @property
    def grants_permission(self):
        return False


def recall(records, key, *, enabled=False, scope=None, at=None, budget=256):
    """One scope, one key. Logical UTC ticks; half-open validity intervals."""
    if enabled is not True:
        return Result("disabled")
    if (not isinstance(scope, str) or not scope.strip()
            or not isinstance(key, str) or not key.strip() or type(at) is not int
            or type(budget) is not int or budget < 0):
        return Result("denied")
    by_id, heads = {}, {}
    for row in records:
        if row.scope != scope:
            continue
        if (not row.id.strip() or row.id in by_id or not row.key.strip()
                or type(row.start) is not int
                or (row.end is not None and
                    (type(row.end) is not int or row.end <= row.start))):
            return Result("invalid")
        by_id[row.id] = row
        if row.start <= at:
            heads.setdefault(row.key, []).append(row)
    for name, rows in heads.items():
        # An expired or withdrawn replacement still shadows all earlier versions.
        latest = max(r.start for r in rows)
        heads[name] = [r for r in rows if r.start == latest]

    def check(row):
        if len(heads.get(row.key, [])) != 1 or heads[row.key][0] != row:
            return "conflict"
        if row.state != "active" or (row.end is not None and at >= row.end):
            return "inactive"
        if not row.source.strip():
            return "unsourced"
        if (type(row.count) is not int or row.count <= 0 or len(row.parts) != row.count
                or any(type(i) is not int or not isinstance(s, str) or not s
                       for i, s in row.parts)
                or sorted(i for i, _ in row.parts) != list(range(row.count))):
            return "incomplete"
        return None

    if key not in heads:
        return Result("unavailable")
    target = heads[key][0]
    # Walk the entire derivation graph. Unknown, cyclic or stale ancestry fails closed.
    stack, path, seen, refs = [(target.id, False)], set(), set(), []
    while stack:
        rid, leaving = stack.pop()
        if leaving:
            path.remove(rid)
            seen.add(rid)
            continue
        if rid in seen:
            continue
        if rid in path or rid not in by_id:
            return Result("lineage")
        row = by_id[rid]
        error = check(row)
        if error:
            return Result(error if rid == target.id else "lineage")
        path.add(rid)
        refs.append(row.source)
        stack.append((rid, True))
        stack.extend((parent, False) for parent in row.parents)
    if sum(len(s.encode("utf-8")) for _, s in target.parts) > budget:
        return Result("budget", pending=target.pending)
    text = "".join(s for _, s in sorted(target.parts))
    return Result("ok", text, tuple(sorted(set(refs))), target.pending)
