"""Cross-record correlation between guard and egress boundaries (M07).

Answers one question per egress record: which request trace produced this
network operation — observed (propagated X-Trace-Id on the outbound
request), possible (exactly one component-matched guard row inside the
time window) or unknown (several candidate traces, no time to compare, or
no candidate at all). Rows with missing monotonic timestamps are never
compared: the result is unknown with a note instead of a guess.
"""
WINDOW_MS = 500.0


def _monotonic_ns(row):
    timestamp = row.get("timestamp") if isinstance(row, dict) else None
    if isinstance(timestamp, dict):
        value = timestamp.get("monotonic_ns")
        if isinstance(value, int) and not isinstance(value, bool):
            return value
    return None


def _egress_component(row):
    component = row.get("component") or row.get("service")
    return component if isinstance(component, str) and component else None


def _guard_component(row):
    component = row.get("component")
    if isinstance(component, str) and component:
        return component
    tool = row.get("tool")
    if isinstance(tool, dict):
        server = tool.get("server")
        if isinstance(server, str) and server:
            return server
    return None


def correlate_guard_to_egress(guard_rows, egress_rows, window_ms: float = WINDOW_MS) -> list[dict]:
    """Attribute each egress row to candidate request traces.

    guard_rows are guard event records (trace_id, principal subject via the
    caller if needed, timestamp.monotonic_ns, tool.server as the component);
    egress_rows are boundary network-operation records (component or
    service, event_id, timestamp, optional propagated trace_id). Output per
    egress row: {egress_event_id, component, candidates (sorted distinct
    guard-side trace ids), attribution: observed|possible|unknown, note}.

    Honesty rules: a propagated trace id is observed even when no guard row
    carries it (the boundary saw the identity; the subject may still be
    unknown); window correlation requires the component to agree and both
    monotonic timestamps to exist; ambiguous windows stay unknown and list
    the candidates rather than picking one.
    """
    window_ns = window_ms * 1_000_000
    guards = [row for row in (guard_rows or []) if isinstance(row, dict)]
    results = []
    for egress in (egress_rows or []):
        if not isinstance(egress, dict):
            continue
        event_id = egress.get("event_id")
        component = _egress_component(egress)
        trace = egress.get("trace_id")
        trace = trace if isinstance(trace, str) and trace else ""
        result = {"egress_event_id": event_id if isinstance(event_id, str) else "",
                  "component": component, "candidates": [], "attribution": "unknown", "note": ""}
        if trace:
            covered = sorted({row.get("trace_id") for row in guards if row.get("trace_id") == trace})
            result["attribution"] = "observed"
            result["candidates"] = covered
            result["note"] = "observed via propagated X-Trace-Id at the egress boundary"
            if not covered:
                result["note"] += "; no guard rows carry this trace, the principal subject stays unknown"
            results.append(result)
            continue
        egress_time = _monotonic_ns(egress)
        if egress_time is None:
            result["note"] = "egress timestamp.monotonic_ns missing; correlation not attempted"
            results.append(result)
            continue
        if component is None:
            result["note"] = "egress component missing; correlation not attempted"
            results.append(result)
            continue
        candidates: set[str] = set()
        time_missing = 0
        for guard in guards:
            if _guard_component(guard) != component:
                continue
            guard_time = _monotonic_ns(guard)
            if guard_time is None:
                time_missing += 1
                continue
            if abs(guard_time - egress_time) <= window_ns:
                guard_trace = guard.get("trace_id")
                if isinstance(guard_trace, str) and guard_trace:
                    candidates.add(guard_trace)
        result["candidates"] = sorted(candidates)
        if len(candidates) == 1:
            result["attribution"] = "possible"
            result["note"] = f"single candidate trace within window_ms={window_ms}"
        elif len(candidates) > 1:
            result["attribution"] = "unknown"
            result["note"] = (f"ambiguous: ambiguity={len(candidates)} within "
                              f"window_ms={window_ms}; attribution=unknown")
        else:
            result["note"] = f"no component-matched guard trace within window_ms={window_ms}"
        if time_missing:
            result["note"] += f"; {time_missing} component-matched guard rows lack timestamps and were not compared"
        results.append(result)
    return results
