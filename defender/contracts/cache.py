"""Versioned authorization decision cache (G3-T02, M02/M07).

The cache stores decide() results keyed by every input the decision is a
function of: policy version, mode, identity (subject, role, tenant scope),
operation, implementation version, an arguments digest and the normalized
resource keys the arguments reference. Old ALLOW decisions must never be
silently reused after any of those change, so each change class has an
explicit InvalidationEvent and apply_invalidation drops exactly the entries
the event names — nothing else. Over-dropping only costs a recompute;
under-dropping reuses stale allows, which is the failure this module exists
to prevent.

run_id/event_id/trace_id/skill are deliberately not key components: decide()
echoes them for correlation and never reads them into a verdict. A cached
decision therefore carries the correlation ids of the call that first
populated the entry, and defender.policy.incremental compares authorization
fields only.

normalize_path is imported from defender.policy.rules although contracts
sits below policy in the module table: cache keys must canonicalize paths
exactly the way the R2 sensitive-read rule does, and a second normalizer
could drift. rules.py depends on nothing in contracts, so the import stays
acyclic.
"""
import copy
import json
import math
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass

from defender.contracts import resolve_operation
from defender.contracts.versions import canonical_hash
from defender.policy.rules import normalize_path

INVALIDATION_KINDS = ("policy_version", "implementation", "revocation", "resource", "ttl_sweep")
_SENSITIVE_READ_OPERATION = "shell-runner.read_file"
_EVENT_FIELD = {"policy_version": "policy_version", "implementation": "service",
                "revocation": "subject", "resource": "resource_key"}


@dataclass(frozen=True)
class DecisionKey:
    """Every decide() input, in comparable form.

    tenant_scope is a sorted tuple of JSON-rendered "key=value" pairs so two
    scopes only share a key when they are the same mapping; resource_keys
    holds the normalized resource identities the arguments reference (used
    by resource invalidations). implementation_version defaults to
    "unbound" for callers that run without the G2 deploy-side bindings.
    """

    policy_version: str
    mode: str
    subject: str | None
    role: str | None
    tenant_scope: tuple
    operation_id: str
    implementation_version: str = "unbound"
    arguments_digest: str = ""
    resource_keys: tuple = ()
    authenticated: bool = False
    capabilities: tuple = ()
    execution_isolated: bool = False
    purpose: str | None = None

    def __post_init__(self):
        for name in ("policy_version", "mode", "operation_id", "implementation_version"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value:
                raise ValueError(f"decision key: {name} must be a non-empty string")
        for name in ("subject", "role"):
            value = getattr(self, name)
            if value is not None and not isinstance(value, str):
                raise ValueError(f"decision key: {name} must be a string or None")
        for name in ("tenant_scope", "resource_keys"):
            value = getattr(self, name)
            if not isinstance(value, tuple) or any(not isinstance(item, str) or not item
                                                   for item in value):
                raise ValueError(f"decision key: {name} must be a tuple of non-empty strings")
        if not isinstance(self.arguments_digest, str):
            raise ValueError("decision key: arguments_digest must be a string (use decision_key())")


@dataclass
class InvalidationEvent:
    """One invalidation, tagged by kind.

    policy_version: a new policy version was activated — entries keyed to
    any other version are stale. implementation: the deployed implementation
    of one service changed — its operations' entries are stale. revocation:
    one subject lost authorization — that subject's entries are stale.
    resource: one resource's labels changed — entries referencing it are
    stale. ttl_sweep: session cleanup swept trace state; it carries no
    authorization meaning (see VersionedAuthorizationCache.apply_invalidation).
    """

    kind: str
    policy_version: str | None = None
    service: str | None = None
    subject: str | None = None
    resource_key: str | None = None
    now_ms: int | None = None

    def __post_init__(self):
        if self.kind not in INVALIDATION_KINDS:
            raise ValueError(f"invalidation event: unknown kind {self.kind!r}")
        field_name = _EVENT_FIELD.get(self.kind)
        if field_name is not None:
            value = getattr(self, field_name)
            if not isinstance(value, str) or not value:
                raise ValueError(f"invalidation event: kind {self.kind!r} needs a non-empty "
                                 f"{field_name}")


def _scope_pair(key, value) -> str:
    # JSON-rendered pair: scope {"tenant": 1} and {"tenant": "1"} must not
    # collapse onto one key, because R1 compares the raw values.
    return f"{key}={json.dumps(value, sort_keys=True, ensure_ascii=False)}"


def _arguments_digest(arguments) -> str:
    """sha256 over canonical JSON of the arguments (sorted keys, no whitespace)."""
    return canonical_hash(arguments if isinstance(arguments, dict) else {})


def resource_keys_of(operation_id: str, arguments) -> tuple:
    """Normalized resource keys the arguments reference.

    Only the sensitive-read operation addresses a durable resource today;
    exec/tenant/lookup arguments name commands and selectors, not files, so
    they contribute no resource key. A later contract that adds another
    file-addressing parameter must be added here, or resource invalidations
    would silently miss those entries.
    """
    if operation_id != _SENSITIVE_READ_OPERATION:
        return ()
    path = arguments.get("path") if isinstance(arguments, dict) else None
    if not isinstance(path, str) or not path:
        return ()
    return (normalize_path(path),)


def decision_key(context, implementation_version: str = "unbound") -> DecisionKey:
    """Build the cache key for one ExecutionContext.

    The operation is resolved through the contract table so the OpenAI alias
    and the "server.tool" id share one entry; an unresolved tool keys on its
    raw name — unknown tools still fail closed, they simply cache like any
    other verdict.
    """
    operation_id = resolve_operation(context.tool) or context.tool
    scope = context.tenant_scope if isinstance(context.tenant_scope, dict) else {}
    return DecisionKey(
        policy_version=context.policy_version,
        mode=context.mode,
        subject=context.subject,
        role=context.role,
        tenant_scope=tuple(sorted(_scope_pair(key, value) for key, value in scope.items())),
        operation_id=operation_id,
        implementation_version=implementation_version,
        arguments_digest=_arguments_digest(context.arguments),
        resource_keys=resource_keys_of(operation_id, context.arguments),
        authenticated=bool(getattr(context, "authenticated", False)),
        capabilities=tuple(sorted(getattr(context, "capabilities", ()))),
        execution_isolated=bool(getattr(context, "execution_isolated", False)),
        purpose=getattr(context, "purpose", None),
    )


class VersionedAuthorizationCache:
    """LRU-bounded decision store with explicit versioned invalidation.

    Stored and returned decisions are deep copies on both sides of the
    cache, so a caller mutating a returned decision (or the dict it passed
    to store) can never poison a shared entry. lookup counts hits/misses;
    stats exposes them plus evictions and the per-kind invalidation counts.
    """

    def __init__(self, max_entries: int = 4096, *, ttl_seconds: float = 60, clock=time.monotonic):
        if not isinstance(max_entries, int) or max_entries < 1:
            raise ValueError("decision cache: max_entries must be a positive int")
        if not isinstance(ttl_seconds, (int, float)) or not math.isfinite(ttl_seconds) or ttl_seconds <= 0:
            raise ValueError("decision cache: ttl_seconds must be positive")
        self.ttl_seconds, self._clock = ttl_seconds, clock
        self._expires = {}
        self.max_entries = max_entries
        self._lock = threading.Lock()
        self._entries: OrderedDict[DecisionKey, dict] = OrderedDict()
        self._hits = 0
        self._misses = 0
        self._evictions_lru = 0
        self._invalidations_by_kind = {kind: 0 for kind in INVALIDATION_KINDS}

    def lookup(self, key: DecisionKey) -> dict | None:
        """Return a copy of the cached decision and refresh LRU order, else None."""
        with self._lock:
            if key in self._entries and self._expires.get(key, 0) <= self._clock():
                del self._entries[key]
                self._expires.pop(key, None)
            decision = self._entries.get(key)
            if decision is None:
                self._misses += 1
                return None
            self._entries.move_to_end(key)
            self._hits += 1
            return copy.deepcopy(decision)

    def store(self, key: DecisionKey, decision: dict) -> None:
        """Cache one decision; past max_entries the least recently used entry goes."""
        with self._lock:
            self._entries[key] = copy.deepcopy(decision)
            self._expires[key] = self._clock() + self.ttl_seconds
            self._entries.move_to_end(key)
            while len(self._entries) > self.max_entries:
                expired_key, _ = self._entries.popitem(last=False)
                self._expires.pop(expired_key, None)
                self._evictions_lru += 1

    def apply_invalidation(self, event: InvalidationEvent) -> int:
        """Drop exactly the entries the event names; returns how many dropped.

        ttl_sweep always drops nothing, by construction: authorization state
        depends on versions, implementations, revocations and resource
        labels — never on session trace TTL. The kind exists so a caller
        forwarding every lifecycle event can assert the sweep is a no-op for
        authorization (the returned 0) instead of silently hoping so.
        """
        with self._lock:
            self._invalidations_by_kind[event.kind] += 1
            if event.kind == "ttl_sweep":
                return 0
            if event.kind == "policy_version":
                stale = [key for key in self._entries if key.policy_version != event.policy_version]
            elif event.kind == "implementation":
                prefix = f"{event.service}."
                stale = [key for key in self._entries if key.operation_id.startswith(prefix)]
            elif event.kind == "revocation":
                stale = [key for key in self._entries if key.subject == event.subject]
            else:
                stale = [key for key in self._entries if event.resource_key in key.resource_keys]
            for key in stale:
                del self._entries[key]
                self._expires.pop(key, None)
            return len(stale)

    def stats(self) -> dict:
        with self._lock:
            return {"entries": len(self._entries), "hits": self._hits, "misses": self._misses,
                    "evictions_lru": self._evictions_lru,
                    "invalidations_by_kind": dict(self._invalidations_by_kind)}
