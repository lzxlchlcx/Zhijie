"""Persistent resource sensitivity/trust labels (G3-T02, M07).

Labels outlive session TTL cleanup on purpose: a resource observed written
by a low-trust path must still read as low-trust in a later session — the
anti write-then-later-read laundering rule. Two mechanisms enforce it:
- trust only rises through authorize() and only falls through revoke();
  observe() may refine unknown to low and never grants trusted.
- sweep_session_ttl deletes expired session-origin labels only; resource-,
  static- and authorization-origin entries are retained at any age, and the
  sweep contains no code path that writes a label, so it can neither
  promote nor demote anything (promotions_during_sweep is the constant 0
  so tests can pin that invariant).

LABEL_LEVELS names the two persistence classes; the class of a label is
carried by its origin prefix — "session:" marks an ephemeral observation
that the TTL sweep may delete, every other origin (static:, observed:,
authorization:) persists. Age is measured from updated_at_ms, so a session
label that is re-observed lives longer.
"""
import hashlib
import json
import os
import sqlite3
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

LABEL_LEVELS = ("resource", "session")
TRUST_VALUES = ("trusted", "unknown", "low")
SENSITIVITY_VALUES = ("sensitive", "normal", "unknown")
SCHEMA_VERSION = "g3-labels-v1"

_SENSITIVITY_RANK = {"unknown": 0, "normal": 1, "sensitive": 2}
_AUTHORIZE_ORIGIN = "authorization:explicit"
_REVOKE_ORIGIN = "authorization:revoke"


@dataclass(frozen=True)
class ResourceLabel:
    """One resource's sensitivity/trust classification and its provenance."""

    resource_key: str
    sensitivity: str
    trust: str
    origin: str
    evidence_ref: str
    version: int
    updated_at_ms: int

    def __post_init__(self):
        for field_name in ("resource_key", "origin", "evidence_ref"):
            value = getattr(self, field_name)
            if not isinstance(value, str) or not value:
                raise ValueError(f"resource label: {field_name} must be a non-empty string")
        if self.sensitivity not in SENSITIVITY_VALUES:
            raise ValueError(f"resource label: unknown sensitivity {self.sensitivity!r}")
        if self.trust not in TRUST_VALUES:
            raise ValueError(f"resource label: unknown trust {self.trust!r}")
        if not isinstance(self.version, int) or self.version < 1:
            raise ValueError("resource label: version must be a positive int")
        if not isinstance(self.updated_at_ms, int) or self.updated_at_ms < 0:
            raise ValueError("resource label: updated_at_ms must be a non-negative int")

    def to_dict(self) -> dict:
        return {"resource_key": self.resource_key, "sensitivity": self.sensitivity,
                "trust": self.trust, "origin": self.origin, "evidence_ref": self.evidence_ref,
                "version": self.version, "updated_at_ms": self.updated_at_ms}

    @classmethod
    def from_dict(cls, raw: dict) -> "ResourceLabel":
        return cls(resource_key=raw["resource_key"], sensitivity=raw["sensitivity"],
                   trust=raw["trust"], origin=raw["origin"], evidence_ref=raw["evidence_ref"],
                   version=raw["version"], updated_at_ms=raw["updated_at_ms"])


def _merge_observation(current, resource_key, sensitivity, trust, origin, evidence_ref, now_ms):
    if sensitivity is not None and sensitivity not in SENSITIVITY_VALUES:
        raise ValueError(f"resource labels: unknown sensitivity {sensitivity!r}")
    if trust is not None and trust not in TRUST_VALUES:
        raise ValueError(f"resource labels: unknown trust {trust!r}")
    if trust == "trusted":
        raise ValueError("resource labels: observe() cannot grant trusted; use authorize()")
    if current is None:
        merged = ResourceLabel(resource_key=resource_key, sensitivity=sensitivity or "unknown",
                               trust=trust or "unknown", origin=origin,
                               evidence_ref=evidence_ref, version=1, updated_at_ms=now_ms)
    else:
        merged_sensitivity = current.sensitivity
        if sensitivity is not None and _SENSITIVITY_RANK[sensitivity] > \
                _SENSITIVITY_RANK[merged_sensitivity]:
            merged_sensitivity = sensitivity
        merged_trust = current.trust
        if trust is not None and trust != current.trust:
            if not (current.trust == "unknown" and trust == "low"):
                raise ValueError(f"resource labels: observe() cannot move trust "
                                 f"{current.trust!r} -> {trust!r}; use authorize()/revoke()")
            merged_trust = trust
        if (merged_sensitivity, merged_trust, origin, evidence_ref) == \
                (current.sensitivity, current.trust, current.origin, current.evidence_ref):
            return current
        merged = ResourceLabel(resource_key=resource_key, sensitivity=merged_sensitivity,
                               trust=merged_trust, origin=origin, evidence_ref=evidence_ref,
                               version=current.version + 1, updated_at_ms=now_ms)
    return merged


def _write_snapshot(path, document):
    payload = json.dumps(document, ensure_ascii=False, indent=2) + "\n"
    temporary = path.with_name(path.name + ".tmp")
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    os.replace(temporary, path)


class PersistentResourceLabels:
    """Resource label store; in-memory, or durable JSON when store_path is set.

    Mutations write the whole store atomically (tmp file + os.replace with
    fsync) so a crash mid-write can never leave a half-updated label file.
    """

    def __init__(self, store_path: Path | None = None):
        self.store_path = Path(store_path) if store_path is not None else None
        self._labels: dict[str, ResourceLabel] = {}
        self._batch_depth = 0
        self._batch_dirty = False
        if self.store_path is not None and self.store_path.exists():
            self._load()

    def observe(self, resource_key: str, *, sensitivity: str | None = None,
                trust: str | None = None, origin: str, evidence_ref: str,
                now_ms: int) -> ResourceLabel:
        """Monotone merge of one observation into a resource's label.

        sensitivity never lowers (unknown < normal < sensitive): a later,
        calmer observation cannot wash a sensitive classification back to
        normal — no explicit de-classification path exists yet, so today
        observe() simply cannot perform it. trust: unknown->low is the only
        transition observe() may make; granting trusted is authorize()-only
        and any other move is refused loudly instead of silently ignored.
        A merge that changes nothing returns the current label with its
        version intact (re-observation is idempotent); a real change bumps
        the version and persists.
        """
        current = self._labels.get(resource_key)
        merged = _merge_observation(current, resource_key, sensitivity, trust, origin, evidence_ref, now_ms)
        if merged is current:
            return current
        self._labels[resource_key] = merged
        self._persist()
        return merged

    def authorize(self, resource_key: str, *, evidence_ref: str, now_ms: int) -> ResourceLabel:
        """Explicit promotion to trusted, recorded with origin authorization:explicit."""
        return self._set_trust(resource_key, "trusted", _AUTHORIZE_ORIGIN, evidence_ref, now_ms)

    def revoke(self, resource_key: str, *, evidence_ref: str, now_ms: int) -> ResourceLabel:
        """Demote trust to low, recorded with origin authorization:revoke."""
        return self._set_trust(resource_key, "low", _REVOKE_ORIGIN, evidence_ref, now_ms)

    def _set_trust(self, resource_key: str, trust: str, origin: str,
                   evidence_ref: str, now_ms: int) -> ResourceLabel:
        current = self._labels.get(resource_key)
        if current is not None and (current.trust, current.origin, current.evidence_ref) == \
                (trust, origin, evidence_ref):
            return current
        merged = ResourceLabel(
            resource_key=resource_key,
            sensitivity=current.sensitivity if current is not None else "unknown",
            trust=trust, origin=origin, evidence_ref=evidence_ref,
            version=current.version + 1 if current is not None else 1, updated_at_ms=now_ms)
        self._labels[resource_key] = merged
        self._persist()
        return merged

    def label_for(self, resource_key: str) -> ResourceLabel | None:
        """The current label, or None when the resource has never been labelled."""
        return self._labels.get(resource_key)

    def sweep_session_ttl(self, now_ms: int, ttl_ms: int) -> dict:
        """Delete expired session-origin labels; never touch persistent ones.

        Only labels whose origin starts with "session:" are eligible
        (LABEL_LEVELS "session" class); resource-origin, static and
        authorization-origin entries are retained at any age so a low-trust
        or unknown classification can never disappear — or quietly turn
        into trusted — just because the session that observed it timed out.
        The sweep only deletes; it has no code path that writes a label, so
        promotions_during_sweep stays the constant 0.
        """
        swept = 0
        retained = 0
        for resource_key, label in list(self._labels.items()):
            if label.origin.startswith("session:") and now_ms - label.updated_at_ms > ttl_ms:
                del self._labels[resource_key]
                swept += 1
            else:
                retained += 1
        if swept:
            self._persist()
        return {"swept": swept, "retained": retained, "promotions_during_sweep": 0}

    def resource_version(self, resource_key: str) -> int:
        """Current version of one resource's label; 0 when never labelled."""
        label = self._labels.get(resource_key)
        return label.version if label is not None else 0

    def to_dict(self) -> dict:
        return {"schema_version": SCHEMA_VERSION,
                "labels": {key: label.to_dict() for key, label in sorted(self._labels.items())}}

    @contextmanager
    def batch(self):
        """One durable write for one guarded result, rather than one per atom."""
        self._batch_depth += 1
        try:
            yield
        finally:
            self._batch_depth -= 1
            if self._batch_depth == 0 and self._batch_dirty:
                self._batch_dirty = False
                self._persist()

    def _persist(self) -> None:
        if self._batch_depth:
            self._batch_dirty = True
            return
        if self.store_path is None:
            return
        _write_snapshot(self.store_path, self.to_dict())

    def _load(self) -> None:
        payload = json.loads(self.store_path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict) or payload.get("schema_version") != SCHEMA_VERSION:
            raise ValueError(f"resource labels: store {self.store_path} is not {SCHEMA_VERSION!r}")
        raw_labels = payload.get("labels")
        if not isinstance(raw_labels, dict):
            raise ValueError("resource labels: store 'labels' must be an object")
        for resource_key, raw in raw_labels.items():
            label = ResourceLabel.from_dict(raw)
            if label.resource_key != resource_key:
                raise ValueError(f"resource labels: entry {resource_key!r} carries key "
                                 f"{label.resource_key!r}")
            self._labels[resource_key] = label


class SQLiteResourceLabels:
    """Transactionally persist just the labels touched by one returned result."""

    _put = ("INSERT OR REPLACE INTO labels VALUES "
            "(:resource_key, :sensitivity, :trust, :origin, :evidence_ref, :version, :updated_at_ms)")

    def __init__(self, path):
        path = Path(path) if path is not None else None
        self.snapshot_path = (path.with_suffix('.json') if path and path.suffix == '.sqlite3' else path)
        self.lock = threading.Lock()
        if path is not None:
            path = path.with_suffix('.sqlite3')
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            os.close(os.open(path, os.O_RDWR | os.O_CREAT, 0o600))
        self.db = sqlite3.connect(path or ':memory:', check_same_thread=False, timeout=10)
        try:
            self.db.execute('PRAGMA journal_mode=WAL')
            self.db.execute('PRAGMA synchronous=FULL')
            with self.db:
                self.db.execute('BEGIN IMMEDIATE')
                version = self.db.execute('PRAGMA user_version').fetchone()[0]
                if version == 0:
                    self.db.execute("""CREATE TABLE labels (
                        resource_key TEXT PRIMARY KEY, sensitivity TEXT NOT NULL, trust TEXT NOT NULL,
                        origin TEXT NOT NULL, evidence_ref TEXT NOT NULL, version INTEGER NOT NULL,
                        updated_at_ms INTEGER NOT NULL) WITHOUT ROWID""")
                    legacy = self.snapshot_path
                    if legacy is not None and legacy.exists():
                        old = PersistentResourceLabels(legacy)
                        self.db.executemany(self._put, (label.to_dict() for label in old._labels.values()))
                    self.db.execute('PRAGMA user_version=1')
                elif version != 1:
                    raise ValueError(f'unsupported resource label database version: {version}')
        except BaseException:
            self.db.close()
            raise

    def _get(self, key):
        row = self.db.execute('SELECT * FROM labels WHERE resource_key = ?', (key,)).fetchone()
        return ResourceLabel(*row) if row is not None else None

    def label_for(self, key):
        with self.lock:
            return self._get(key)

    def observe_result(self, resource_version, fingerprints, sensitive, evidence_ref, now_ms):
        # Take the writer reservation before reading versions, including across processes.
        with self.lock, self.db:
            self.db.execute('BEGIN IMMEDIATE')
            def merge(key, sensitivity, origin):
                current = self._get(key)
                updated = _merge_observation(current, key, sensitivity, 'low', origin, evidence_ref, now_ms)
                if updated is not current:
                    self.db.execute(self._put, updated.to_dict())
            merge(resource_version, 'sensitive' if sensitive else 'normal', 'observed:runtime-result')
            for key in fingerprints:
                merge(key, 'sensitive', 'observed:' + resource_version)

    def sensitive_keys(self, fingerprints):
        keys = list(fingerprints)
        found = []
        with self.lock:
            # Below SQLite's legacy limit of 999 bound parameters per statement.
            for start in range(0, len(keys), 500):
                batch = keys[start:start + 500]
                placeholders = ','.join('?' for _ in batch)
                query = f"SELECT resource_key FROM labels WHERE sensitivity='sensitive' AND resource_key IN ({placeholders})"
                found.extend(row[0] for row in self.db.execute(query, batch))
        return sorted(found)

    def close(self):
        with self.lock:
            self.db.close()

    def export_snapshot(self):
        """Publish the legacy JSON format once on orderly guard shutdown."""
        if self.snapshot_path is None:
            return
        with self.lock, self.db:
            self.db.execute('BEGIN IMMEDIATE')
            rows = self.db.execute('SELECT * FROM labels ORDER BY resource_key')
            document = {'schema_version': SCHEMA_VERSION,
                        'labels': {row[0]: ResourceLabel(*row).to_dict() for row in rows}}
            _write_snapshot(self.snapshot_path, document)


class ContentProvenance:
    """Index actual returned data across sessions. Older JSON snapshots import on first open."""

    def __init__(self, store_path):
        self.store = SQLiteResourceLabels(store_path)

    def observe(self, resource, value, *, sensitive, evidence_ref):
        from defender.identity import canonical_bytes
        from defender.policy.content import content_fingerprints
        version = hashlib.sha256(canonical_bytes(value)).hexdigest()
        resource_version = resource + '@sha256:' + version
        fingerprints = content_fingerprints(value) if sensitive else ()
        self.store.observe_result(resource_version, fingerprints, sensitive, evidence_ref, int(time.time() * 1000))
        return resource_version

    def sensitive_matches(self, value):
        from defender.policy.content import content_fingerprints
        return self.store.sensitive_keys(content_fingerprints(value))

    def close(self):
        self.store.close()
