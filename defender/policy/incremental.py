"""Incremental policy evaluation against a full-recompute reference (G3-T01).

G3-A01 requires the same decisions from the cached incremental engine and
the uncached full recomputation over one live event stream, with every
invalidation delivered to the cache as an event. Because B2 decide() is a
pure function of the ExecutionContext, equivalence can only fail two ways:
the cache key omits an input decide() reads, or an invalidation was missed.
replay_equivalence surfaces every difference verbatim; a difference is a
defect to fix first, never an optimization opportunity to bank.
"""
from defender.contracts.cache import InvalidationEvent, VersionedAuthorizationCache, decision_key
from defender.policy import decide

_COMPARED_FIELDS = ("action", "alerted", "reason", "evidence_ids", "policy_version", "schema_version")


def _authorization_view(decision: dict) -> dict:
    return {field: decision.get(field) for field in _COMPARED_FIELDS}


class FullRecomputeEngine:
    """Reference implementation: every call runs decide() from scratch.

    implementation_version is accepted for signature parity only: B2
    decide() does not read the implementation binding (the G2 boundary
    gates that before decide() runs). The cache still keys on it so a later
    engine that does read it cannot serve stale entries.
    """

    def decide(self, context, implementation_version: str = "unbound") -> dict:
        return decide(context)


class IncrementalPolicyEngine:
    """decide() fronted by the versioned authorization cache.

    A cache hit returns the stored copy unchanged. Correctness note: since
    decide() is pure in the context, a wrong answer here means the key
    missed an input decide() reads or an invalidation was skipped — the
    replay regression exists to catch exactly that. Cached decisions carry
    the run_id/event_id of the call that first populated the entry; those
    are correlation echoes, not decision outputs, and never affect the
    compared verdict fields.
    """

    def __init__(self, cache: VersionedAuthorizationCache | None = None):
        self.cache = cache if cache is not None else VersionedAuthorizationCache()

    def decide(self, context, implementation_version: str = "unbound") -> dict:
        """Cache hit returns the stored copy; a miss runs decide() and stores it."""
        key = decision_key(context, implementation_version)
        cached = self.cache.lookup(key)
        if cached is not None:
            return cached
        decision = decide(context)
        self.cache.store(key, decision)
        return decision

    def notify(self, event: InvalidationEvent) -> int:
        """Forward one invalidation to the cache; returns the dropped-entry count."""
        return self.cache.apply_invalidation(event)

    def stats(self) -> dict:
        return self.cache.stats()


def replay_equivalence(events: list) -> dict:
    """G3-A01 preregistered harness: full vs incremental over one event stream.

    events is a list of {"type": "call", "context": ExecutionContext,
    "implementation_version": str} and {"type": "invalidation", "event":
    {kind, ...}} entries in stream order; the caller builds the contexts.
    Every "call" runs through both engines and the six authorization fields
    are compared with full deep equality (run_id/event_id are correlation
    echoes and excluded — see IncrementalPolicyEngine). Any difference is
    reported verbatim in "differences"; the harness never papers over a
    mismatch to force decision_equal True.
    """
    full = FullRecomputeEngine()
    incremental = IncrementalPolicyEngine()
    differences = []
    calls = 0
    invalidations = 0
    for index, event in enumerate(events):
        kind = event.get("type")
        if kind == "invalidation":
            invalidations += 1
            incremental.notify(InvalidationEvent(**event["event"]))
            continue
        if kind != "call":
            raise ValueError(f"replay equivalence: unknown event type {kind!r} at index {index}")
        calls += 1
        context = event["context"]
        implementation_version = event.get("implementation_version", "unbound")
        full_decision = full.decide(context, implementation_version)
        incremental_decision = incremental.decide(context, implementation_version)
        if _authorization_view(full_decision) != _authorization_view(incremental_decision):
            differences.append({"index": index, "full": full_decision,
                                "incremental": incremental_decision})
    return {"calls": calls, "invalidations": invalidations, "differences": differences,
            "cache_hits": incremental.stats()["hits"], "decision_equal": not differences}
