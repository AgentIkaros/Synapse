"""Offline work-order ledger. No network, credentials, or execution adapters."""
from dataclasses import asdict, dataclass
from hashlib import sha256
import json
import re
import sqlite3
import time


class Refused(ValueError):
    pass


def digest(value):
    data = json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":"))
    return sha256(data.encode("ascii")).hexdigest()


def _check(condition, reason):
    if not condition:
        raise Refused(reason)


def _hash(value):
    return type(value) is str and re.fullmatch("[a-f0-9]{64}", value)


@dataclass(frozen=True)
class Order:
    version: int
    project: str
    task: str
    round: int
    action: str
    resource: str
    input_sha256: str
    source: str
    target: str
    call: str
    scope: str

    def __post_init__(self):
        _check(type(self.version) is int and self.version == 1, "unsupported version")
        _check(type(self.round) is int and 0 < self.round < 2**63, "invalid round")
        for field in (self.project, self.task, self.resource, self.source, self.target, self.call):
            _check(type(field) is str and re.fullmatch("[a-z][a-z0-9_-]{0,63}", field),
                   "canonical alias required")
        _check(self.source != self.target and _hash(self.input_sha256), "invalid binding")
        _check((self.action, self.scope) in (("mock-put", "local-only"),
                                             ("external-observation", "read-only")),
               "unsupported action or scope")

    @property
    def binding(self):
        return digest(asdict(self))

    @property
    def key(self):
        return digest([self.project, self.task, self.round, self.action, self.resource])


@dataclass(frozen=True)
class Grant:
    """Host-only snapshot, refreshed for each operation. Never parse from a job."""
    binding: str
    allowed: bool
    expires_utc: int


@dataclass(frozen=True)
class Receipt:
    version: int
    binding: str
    issuer: str
    evidence_sha256: str


class Ledger:
    def __init__(self, path):
        self.db = sqlite3.connect(path, timeout=3)
        self.db.executescript("""
          CREATE TABLE IF NOT EXISTS orders(
            id TEXT PRIMARY KEY, call TEXT UNIQUE NOT NULL, binding TEXT UNIQUE NOT NULL,
            body TEXT NOT NULL, evidence TEXT
          );
          CREATE TABLE IF NOT EXISTS mock_objects(
            id TEXT PRIMARY KEY REFERENCES orders(id), proof TEXT NOT NULL
          );
        """)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.db.close()

    def _row(self, order):
        rows = self.db.execute("SELECT binding,evidence,id,call,body FROM orders WHERE id=? OR call=? OR binding=?",
                               (order.key, order.call, order.binding)).fetchall()
        if not rows:
            return None
        row=rows[0]
        _check(len(rows)==1 and row[0]==order.binding and row[2:4]==(order.key,order.call),
               "conflicting order or reused call")
        # Only compare the canonical stored body. Do not execute or trust its fields.
        _check(row[4]==json.dumps(asdict(order)), "inconsistent order body")
        return row[:2]

    def register(self, order, grant, *, sender):
        """One synthetic transaction, or a passive record of an unresolved external event."""
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            _check(sender == order.source, "wrong source")
            _check(type(grant) is Grant and grant.allowed is True and
                   grant.binding == order.binding and type(grant.expires_utc) is int and
                   grant.expires_utc > time.time(), "grant denied or expired")
            _check(self._row(order) is None, "replay")
            self.db.execute("INSERT INTO orders VALUES(?,?,?,?,NULL)",
                            (order.key, order.call, order.binding, json.dumps(asdict(order))))
            if order.action == "mock-put":
                proof = digest(["mock-object-v1", order.binding, order.input_sha256])
                self.db.execute("INSERT INTO mock_objects VALUES(?,?)", (order.key, proof))
                return Receipt(1, order.binding, order.target, proof)
            return None

    def acknowledge(self, order, receipt, *, observed_issuer):
        """Accept only the receiver's local proof, never a status claim alone."""
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            row = self._row(order)
            _check(row is not None and row[1] is None, "unknown or already acknowledged")
            proof = self.db.execute("SELECT proof FROM mock_objects WHERE id=?",
                                    (order.key,)).fetchone()
            _check(proof and type(receipt) is Receipt and type(receipt.version) is int and
                   receipt.version == 1 and receipt.binding == order.binding and
                   receipt.issuer == observed_issuer == order.target and
                   order.action == "mock-put" and receipt.evidence_sha256 == proof[0] ==
                   digest(["mock-object-v1",order.binding,order.input_sha256]), "receipt not verified")
            self.db.execute("UPDATE orders SET evidence=? WHERE id=?", (proof[0], order.key))

    def status(self, order):
        with self.db:
            self.db.execute("BEGIN")
            row = self._row(order)
            if not row:
                return {"state": "NO_RECORD"}
            if order.action == "external-observation":
                return {"state": "RECONCILE_ONLY"}
            proof = self.db.execute("SELECT proof FROM mock_objects WHERE id=?",
                                    (order.key,)).fetchone()
            _check(proof and proof[0] == digest(["mock-object-v1", order.binding,
                                                 order.input_sha256]) and
                   row[1] in (None, proof[0]), "inconsistent local evidence")
            return {"state": "ACK_VERIFIED" if row[1] else "LOCAL_EFFECT_FOUND",
                    "evidence_sha256": proof[0]}


def diagnose(ledger, order, signal):
    """Read only. A transport symptom never authorizes a retry."""
    _check(signal in ("Reconnecting 5/5", "disconnect", "resume"), "unknown signal")
    current = ledger.status(order)
    return dict(current, signal=signal, automatic_retry=False, release_authorized=False)
