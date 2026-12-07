"""Provenance graph, cross-layer construction, deny evidence subgraph (M07).

build_graph joins the audit records of the tool guard, the egress boundary
and the framework entry boundary into one graph with honest edge levels:
observed only where records give first-hand evidence (same record, same
event id, propagated trace id); possible for time-window correlation; and
no edge at all where a required field is missing — the node is marked
observation_status="unknown" instead. Nothing is ever guessed into
observed.

Node kinds are fixed: principal, component, tool_call, network_op,
entry_request, resource, decision, destination. Guard tool_result events
are recorded as resource-kind observation nodes; the enforcement point of
a decision is the boundary record sharing its event id (network_op for
egress, tool_call for the guard, entry_request for the frame gate).
"""
from dataclasses import dataclass

from defender.provenance.attribution import WINDOW_MS, correlate_guard_to_egress
from defender.provenance.edges import EDGE_LEVELS, ProvenanceEdge, validate_edge

NODE_KINDS = ("principal", "component", "tool_call", "network_op", "entry_request",
              "resource", "decision", "destination", "enforcement")
OBSERVATION_STATUSES = ("observed", "unknown")

KIND_PRINCIPAL_TO_TOOL_CALL = "principal->tool_call"
KIND_TOOL_CALL_TO_NETWORK_OP = "tool_call->network_op"
KIND_TOOL_CALL_TO_TOOL_RESULT = "tool_call->tool_result"
KIND_COMPONENT_TO_NETWORK_OP = "component->network_op"
KIND_NETWORK_OP_TO_DESTINATION = "network_op->destination"
KIND_ENTRY_TO_COMPONENT = "entry_request->component"
KIND_DECISION_TO_ENFORCEMENT = "decision->enforcement"


@dataclass
class ProvenanceNode:
    """One graph entity with its own observation status."""

    node_id: str
    kind: str
    label: str
    evidence_refs: tuple[str, ...] = ()
    observation_status: str = "observed"

    def to_dict(self) -> dict:
        return {"node_id": self.node_id, "kind": self.kind, "label": self.label,
                "evidence_refs": list(self.evidence_refs),
                "observation_status": self.observation_status}

    @classmethod
    def from_dict(cls, raw: dict) -> "ProvenanceNode":
        return cls(node_id=raw["node_id"], kind=raw["kind"], label=raw["label"],
                   evidence_refs=tuple(raw.get("evidence_refs", ())),
                   observation_status=raw.get("observation_status", "observed"))


def _node(node: ProvenanceNode) -> ProvenanceNode:
    for field_name in ("node_id", "kind", "label"):
        value = getattr(node, field_name)
        if not isinstance(value, str) or not value:
            raise ValueError(f"provenance node: {field_name} must be a non-empty string")
    if node.kind not in NODE_KINDS:
        raise ValueError(f"provenance node: unknown kind {node.kind!r}")
    if node.observation_status not in OBSERVATION_STATUSES:
        raise ValueError(f"provenance node: unknown observation_status {node.observation_status!r}")
    if not isinstance(node.evidence_refs, tuple) or any(
            not isinstance(ref, str) or not ref for ref in node.evidence_refs):
        raise ValueError("provenance node: evidence_refs must be a tuple of non-empty strings")
    return node


class ProvenanceGraph:
    """Node/edge store; every edge is validated and needs both endpoints."""

    def __init__(self):
        self.nodes: dict[str, ProvenanceNode] = {}
        self.edges: dict[str, ProvenanceEdge] = {}

    def add_node(self, node: ProvenanceNode) -> ProvenanceNode:
        node = _node(node)
        if node.node_id in self.nodes:
            raise ValueError(f"provenance graph: duplicate node {node.node_id!r}")
        self.nodes[node.node_id] = node
        return node

    def add_edge(self, edge: ProvenanceEdge) -> ProvenanceEdge:
        validate_edge(edge)
        if edge.edge_id in self.edges:
            raise ValueError(f"provenance graph: duplicate edge {edge.edge_id!r}")
        for endpoint in (edge.source, edge.target):
            if endpoint not in self.nodes:
                raise ValueError(f"provenance graph: edge {edge.edge_id!r} references unknown node {endpoint!r}")
        self.edges[edge.edge_id] = edge
        return edge

    def edges_by_level(self) -> dict[str, list[ProvenanceEdge]]:
        """All four levels, each with the edges at that level in insertion order."""
        levels = {level: [] for level in EDGE_LEVELS}
        for edge in self.edges.values():
            levels[edge.level].append(edge)
        return levels

    def to_dict(self) -> dict:
        return {"nodes": [node.to_dict() for node in self.nodes.values()],
                "edges": [{"edge_id": edge.edge_id, "kind": edge.kind, "source": edge.source,
                           "target": edge.target, "level": edge.level,
                           "evidence_refs": list(edge.evidence_refs), "note": edge.note}
                          for edge in self.edges.values()]}

    @classmethod
    def from_dict(cls, payload: dict) -> "ProvenanceGraph":
        graph = cls()
        for raw in (payload or {}).get("nodes", []):
            graph.add_node(ProvenanceNode.from_dict(raw))
        for raw in (payload or {}).get("edges", []):
            graph.add_edge(ProvenanceEdge(
                edge_id=raw["edge_id"], kind=raw["kind"], source=raw["source"],
                target=raw["target"], level=raw["level"],
                evidence_refs=tuple(raw.get("evidence_refs", ())), note=raw.get("note", "")))
        return graph


def _rows(records, key):
    value = (records or {}).get(key)
    if not isinstance(value, list):
        return []
    return [row for row in value if isinstance(row, dict)]


def _refs(kind, row):
    refs = [f"{kind}:{row.get('event_id')}"]
    evidence_ref = row.get("evidence_ref")
    if isinstance(evidence_ref, str) and evidence_ref:
        refs.append(evidence_ref)
    return tuple(refs)


def _principal_node_id(row):
    principal = row.get("principal")
    subject = principal.get("subject") if isinstance(principal, dict) else None
    verified_by = principal.get("verified_by", "") if isinstance(principal, dict) else ""
    if ((row.get("details") or {}).get("identity_status") == "anonymous_transport"
            or str(verified_by).startswith("guard_transport") or verified_by in {"unverified", "unknown"}):
        return "principal:unknown"
    if isinstance(subject, str) and subject:
        return f"principal:{subject}"
    return "principal:unknown"


def build_graph(records, window_ms: float = WINDOW_MS) -> ProvenanceGraph:
    """Build the cross-layer provenance graph from boundary audit records.

    records maps record kinds to jsonl line dicts; missing keys are
    tolerated. Construction rules (levels are honest, never upgraded):
    - principal->tool_call: observed when the guard event binds a subject
      (trusted on-behalf-of headers in the same record); a missing subject
      yields the shared principal:unknown node with observation_status
      "unknown" and no edge.
    - tool_call->network_op: observed only with a propagated trace id;
      otherwise time-window correlation marks it possible (single
      candidate) or possible-with-ambiguity (attribution stays unknown);
      missing timestamps produce no edge.
    - component->network_op, network_op->destination, entry_request->
      component: observed — same record, component identity anchored by the
      platform-side source ip binding.
    - decision->enforcement and tool_call->tool_result: observed when the
      records share the event id (or the result row names call_event_id).
    """
    graph = ProvenanceGraph()

    def ensure(node: ProvenanceNode) -> ProvenanceNode:
        if node.node_id not in graph.nodes:
            graph.add_node(node)
        return node

    def link(edge_id, kind, source, target, level, refs=(), note=""):
        if source in graph.nodes and target in graph.nodes and edge_id not in graph.edges:
            graph.add_edge(ProvenanceEdge(edge_id=edge_id, kind=kind, source=source,
                                          target=target, level=level, evidence_refs=refs, note=note))

    def decision_node(row, kind):
        event_id = row.get("decision_id") or row.get("event_id")
        if not isinstance(event_id, str) or not event_id:
            return None
        action = row.get("action") if isinstance(row.get("action"), str) else "unknown_action"
        reason = row.get("reason") if isinstance(row.get("reason"), str) else "no reason recorded"
        ensure(ProvenanceNode(node_id=f"decision:{event_id}", kind="decision",
                              label=f"{action}: {reason}", evidence_refs=_refs(kind, row)))
        return event_id

    guard_decisions = _rows(records, "guard_decisions")
    egress_decisions = _rows(records, "egress_decisions")
    frame_decisions = _rows(records, "frame_decisions")
    guard_decision_ids = {row.get("event_id") for row in guard_decisions}
    egress_decision_ids = {row.get("event_id") for row in egress_decisions}
    frame_decision_ids = {row.get("event_id") for row in frame_decisions}
    for row in guard_decisions:
        decision_node(row, "guard_decisions")
    for row in egress_decisions:
        decision_node(row, "egress_decisions")
    for row in frame_decisions:
        decision_node(row, "frame_decisions")

    # Guard events: tool calls (with principal attribution) and tool results.
    tool_call_rows = []
    for row in _rows(records, "guard_events"):
        event_id = row.get("event_id")
        if not isinstance(event_id, str) or not event_id:
            continue
        event_type = row.get("event_type")
        tool = row.get("tool") if isinstance(row.get("tool"), dict) else {}
        server = tool.get("server") if isinstance(tool.get("server"), str) else "?"
        name = tool.get("name") if isinstance(tool.get("name"), str) else "?"
        refs = _refs("guard_events", row)
        if event_type == "tool_call":
            call_node = ensure(ProvenanceNode(node_id=f"tool_call:{event_id}", kind="tool_call",
                                              label=f"{server}.{name}", evidence_refs=refs))
            tool_call_rows.append(row)
            subject_known = _principal_node_id(row) != "principal:unknown"
            principal_id = _principal_node_id(row)
            principal = ensure(ProvenanceNode(
                node_id=principal_id, kind="principal",
                label="unidentified principal" if not subject_known else principal_id.removeprefix("principal:"),
                observation_status="observed" if subject_known else "unknown"))
            if subject_known:
                trace = row.get("trace_id")
                note = "subject bound from on-behalf-of headers" + (f", trace_id={trace}" if trace else "")
                link(f"{principal_id}->tool_call:{event_id}", KIND_PRINCIPAL_TO_TOOL_CALL,
                     principal_id, call_node.node_id, "observed", refs, note)
            if event_id in guard_decision_ids:
                link(f"decision:{event_id}->tool_call:{event_id}", KIND_DECISION_TO_ENFORCEMENT,
                     f"decision:{event_id}", call_node.node_id, "observed", refs,
                     "decision and boundary record share the event id")
        elif event_type == "tool_result":
            result_node = ensure(ProvenanceNode(node_id=f"resource:tool_result:{event_id}", kind="resource",
                                                label=f"tool result observation {server}.{name}",
                                                evidence_refs=refs))
            call_id = row.get("call_event_id") or (row.get("details") or {}).get("call_event_id") or (row.get("details") or {}).get("call_id")
            call_id = call_id if isinstance(call_id, str) and call_id else event_id
            call_node_id = f"tool_call:{call_id}"
            if call_node_id in graph.nodes and graph.nodes[call_node_id].kind == "tool_call":
                link(f"{call_node_id}->tool_result:{event_id}", KIND_TOOL_CALL_TO_TOOL_RESULT,
                     call_node_id, result_node.node_id, "observed", refs,
                     "result row names the call event id")

    # Explicit v2 references connect the full chain. Historical UUIDs are
    # never repaired by ordering/time correlation or a shared trace alone.
    def reference(row, name):
        return row.get(name) or (row.get("details") or {}).get(name)

    for row in guard_decisions:
        decision_id = reference(row, "decision_id")
        call_id = reference(row, "call_id")
        if decision_id and call_id:
            link(f"tool_call:{call_id}->decision:{decision_id}", "tool_call->decision",
                 f"tool_call:{call_id}", f"decision:{decision_id}", "observed",
                 _refs("guard_decisions", row), "decision explicitly references call_id")
    for row in _rows(records, "guard_enforcements"):
        enforcement_id = reference(row, "enforcement_id")
        decision_id = reference(row, "decision_id")
        if not enforcement_id:
            continue
        node_id = f"enforcement:{enforcement_id}"
        ensure(ProvenanceNode(node_id=node_id, kind="enforcement",
                              label=str(row.get("execution_status", "unknown")),
                              evidence_refs=_refs("guard_enforcements", row)))
        if decision_id:
            link(f"decision:{decision_id}->{node_id}", KIND_DECISION_TO_ENFORCEMENT,
                 f"decision:{decision_id}", node_id, "observed",
                 _refs("guard_enforcements", row), "enforcement explicitly references decision_id")
    for row in _rows(records, "guard_events"):
        if row.get("event_type") != "tool_result":
            continue
        result_id = reference(row, "result_id")
        enforcement_id = reference(row, "enforcement_id")
        if result_id and enforcement_id:
            link(f"enforcement:{enforcement_id}->result:{result_id}", "enforcement->result",
                 f"enforcement:{enforcement_id}", f"resource:tool_result:{row.get('event_id')}",
                 "observed", _refs("guard_events", row), "result explicitly references enforcement_id")

    # Egress boundary: network operations, components, destinations, decisions.
    egress_rows = _rows(records, "egress_events")
    correlations = correlate_guard_to_egress(tool_call_rows, egress_rows, window_ms)
    for row, correlation in zip(egress_rows, correlations):
        event_id = row.get("event_id")
        if not isinstance(event_id, str) or not event_id:
            continue
        refs = _refs("egress_events", row)
        method = row.get("method") if isinstance(row.get("method"), str) else "?"
        path = row.get("path") if isinstance(row.get("path"), str) else "?"
        network_node = ensure(ProvenanceNode(node_id=f"network_op:{event_id}", kind="network_op",
                                             label=f"{method} {path}", evidence_refs=refs))
        component = correlation.get("component")
        if isinstance(component, str) and component:
            source_ip = row.get("source_ip")
            label = f"{component} (source ip {source_ip})" if isinstance(source_ip, str) and source_ip else component
            component_node = ensure(ProvenanceNode(node_id=f"component:{component}", kind="component",
                                                   label=label, evidence_refs=refs))
            link(f"component:{component}->network_op:{event_id}", KIND_COMPONENT_TO_NETWORK_OP,
                 component_node.node_id, network_node.node_id, "observed", refs,
                 "component identity from the platform-side source ip binding")
        destination_host = row.get("destination_host")
        if isinstance(destination_host, str) and destination_host:
            destination_node = ensure(ProvenanceNode(node_id=f"destination:{destination_host}",
                                                     kind="destination", label=destination_host,
                                                     evidence_refs=refs))
            link(f"network_op:{event_id}->destination:{destination_host}",
                 KIND_NETWORK_OP_TO_DESTINATION, network_node.node_id,
                 destination_node.node_id, "observed", refs, "same boundary record")

        def guard_calls_with_trace(trace):
            return [call for call in tool_call_rows if call.get("trace_id") == trace
                    and isinstance(call.get("event_id"), str)]

        candidates = correlation.get("candidates") or []
        if correlation.get("attribution") == "observed":
            for trace in candidates:
                for call in guard_calls_with_trace(trace):
                    call_id = call["event_id"]
                    link(f"tool_call:{call_id}->network_op:{event_id}", KIND_TOOL_CALL_TO_NETWORK_OP,
                         f"tool_call:{call_id}", network_node.node_id, "observed", refs,
                         "propagated X-Trace-Id on the outbound request")
        elif candidates:
            ambiguous = correlation.get("attribution") != "possible"
            note = (f"ambiguous window correlation: ambiguity={len(candidates)}, attribution=unknown, "
                    f"window_ms={window_ms}" if ambiguous else
                    f"window correlation: single candidate trace (candidates=1, window_ms={window_ms})")
            for trace in candidates:
                for call in guard_calls_with_trace(trace):
                    call_id = call["event_id"]
                    link(f"tool_call:{call_id}->network_op:{event_id}", KIND_TOOL_CALL_TO_NETWORK_OP,
                         f"tool_call:{call_id}", network_node.node_id, "possible", refs, note)
        if event_id in egress_decision_ids:
            link(f"decision:{event_id}->network_op:{event_id}", KIND_DECISION_TO_ENFORCEMENT,
                 f"decision:{event_id}", network_node.node_id, "observed", refs,
                 "decision and boundary record share the event id")

    # Framework entry boundary.
    frame_event_ids = set()
    for row in _rows(records, "frame_events"):
        event_id = row.get("event_id")
        if not isinstance(event_id, str) or not event_id:
            continue
        refs = _refs("frame_events", row)
        entry_id = row.get("entry_id") if isinstance(row.get("entry_id"), str) else "entry:unknown"
        entry_node = ensure(ProvenanceNode(node_id=f"entry_request:{event_id}", kind="entry_request",
                                           label=entry_id, evidence_refs=refs))
        frame_event_ids.add(event_id)
        component = row.get("component")
        if isinstance(component, str) and component:
            component_node = ensure(ProvenanceNode(node_id=f"component:{component}", kind="component",
                                                   label=component, evidence_refs=refs))
            link(f"entry_request:{event_id}->component:{component}", KIND_ENTRY_TO_COMPONENT,
                 entry_node.node_id, component_node.node_id, "observed", refs,
                 "entry identity and component in the same gate record")
        if event_id in frame_decision_ids:
            link(f"decision:{event_id}->entry_request:{event_id}", KIND_DECISION_TO_ENFORCEMENT,
                 f"decision:{event_id}", entry_node.node_id, "observed", refs,
                 "decision and gate record share the event id")
    return graph


def _closure(graph: ProvenanceGraph, start: str, forward: bool) -> tuple[set[str], set[str]]:
    """Node and edge ids reachable from start over incoming (or outgoing) edges."""
    adjacency: dict[str, list[ProvenanceEdge]] = {}
    for edge in graph.edges.values():
        key = edge.source if forward else edge.target
        adjacency.setdefault(key, []).append(edge)
    seen_nodes, seen_edges = set(), set()
    frontier = [start]
    while frontier:
        current = frontier.pop()
        for edge in adjacency.get(current, ()):
            if edge.edge_id in seen_edges:
                continue
            seen_edges.add(edge.edge_id)
            neighbour = edge.target if forward else edge.source
            if neighbour not in seen_nodes:
                seen_nodes.add(neighbour)
                frontier.append(neighbour)
    return seen_nodes, seen_edges


def _observed_reachable(graph: ProvenanceGraph, start: str, kinds: tuple[str, ...]) -> bool:
    """True when a node of the given kinds is reachable over observed edges only."""
    reverse: dict[str, list[ProvenanceEdge]] = {}
    for edge in graph.edges.values():
        if edge.level == "observed":
            reverse.setdefault(edge.target, []).append(edge)
    # The decision's own evidence chain starts at its enforcement targets,
    # so those nodes seed the walk alongside the root.
    frontier = [start] + [edge.target for edge in graph.edges.values()
                          if edge.kind == KIND_DECISION_TO_ENFORCEMENT and edge.source == start]
    seen = set()
    while frontier:
        current = frontier.pop()
        for edge in reverse.get(current, ()):
            if edge.source in seen:
                continue
            if graph.nodes[edge.source].kind in kinds:
                return True
            seen.add(edge.source)
            frontier.append(edge.source)
    return False


def deny_evidence_subgraph(graph: ProvenanceGraph, decision_event_id: str) -> dict:
    """Verifiable evidence subgraph for one deny decision, gaps listed honestly.

    Anchors on decision:<id>; walks upstream to the principal / tool call /
    network operation / entry / component / destination evidence and
    downstream to the enforcement confirmation. Every missing link is named
    in "missing" with its cause — a subgraph never implies attribution it
    cannot show (G2-A06).
    """
    root_id = f"decision:{decision_event_id}"
    if root_id not in graph.nodes:
        raise ValueError(f"provenance subgraph: no decision node {root_id!r}")
    # A decision is a source: its enforcement edge leads to the boundary
    # record, and the evidence chain continues upstream from there. The
    # reverse walk seeds only at the root and its direct enforcement
    # targets — deeper descendants (e.g. a shared destination node) must
    # not pull sibling decisions into this subgraph.
    down_nodes, down_edges = _closure(graph, root_id, forward=True)
    enforcement_targets = {edge.target for edge in graph.edges.values()
                           if edge.kind == KIND_DECISION_TO_ENFORCEMENT and edge.source == root_id}
    up_nodes, up_edges = set(), set()
    for seed in {root_id} | enforcement_targets:
        seed_nodes, seed_edges = _closure(graph, seed, forward=False)
        up_nodes |= seed_nodes
        up_edges |= seed_edges
    node_ids = {root_id} | down_nodes | up_nodes
    edge_ids = down_edges | up_edges
    sub_nodes = [graph.nodes[node_id].to_dict() for node_id in graph.nodes if node_id in node_ids]
    sub_edges = [edge.to_dict() for edge in graph.edges.values() if edge.edge_id in edge_ids]
    root = graph.nodes[root_id]

    missing: list[str] = []
    ancestors = [graph.nodes[node_id] for node_id in up_nodes]
    principals = [node for node in ancestors if node.kind == "principal"]
    if not principals:
        missing.append("user attribution unknown: no principal node reachable upstream "
                       "(subject missing on the guard record or no propagated trace at the egress boundary)")
    elif not _observed_reachable(graph, root_id, ("principal",)):
        missing.append("user attribution not observed: the upstream path crosses possible-level "
                       "window correlation only, so the subject stays a candidate, not a fact")
    if not any(node.kind in ("tool_call", "network_op", "entry_request") for node in ancestors):
        missing.append("no upstream activity evidence linked to this decision: the boundary record "
                       "and the decision share no event id")
    if not any(edge.kind == KIND_DECISION_TO_ENFORCEMENT and edge.source == root_id
               for edge in graph.edges.values()):
        missing.append("no enforcement confirmation linked to this decision: no boundary record "
                       "carries the decision event id")
    network_ops = [node for node in ancestors if node.kind == "network_op"]
    if network_ops and not any(node.kind == "component" for node in ancestors):
        missing.append("component attribution missing: the network operation carries no platform-side "
                       "source ip binding")
    if network_ops and not any(node.kind == "destination" for node in ancestors):
        missing.append("destination attribution missing: the network operation records no destination "
                       "identity")
    # Legacy boundary edges may establish useful attribution but cannot
    # stand in for explicit enforcement and terminal result records.
    calls = [edge.source for edge in graph.edges.values()
             if edge.kind == "tool_call->decision" and edge.target == root_id and edge.level == "observed"]
    confirmations = [edge.target for edge in graph.edges.values()
                     if edge.kind == KIND_DECISION_TO_ENFORCEMENT and edge.source == root_id
                     and edge.level == "observed" and graph.nodes[edge.target].kind == "enforcement"]
    chain_missing = []
    if len(calls) != 1:
        chain_missing.append("explicit_unique_call_to_decision")
    if len(confirmations) != 1:
        chain_missing.append("explicit_unique_enforcement_confirmation")
    if not _observed_reachable(graph, root_id, ("principal",)):
        chain_missing.append("observed_principal")
    if len(confirmations) == 1:
        if graph.nodes[confirmations[0]].label != "enforced_deny":
            chain_missing.append("enforced_deny_status")
        results = [edge.target for edge in graph.edges.values()
                   if edge.source == confirmations[0] and edge.kind == "enforcement->result"
                   and edge.level == "observed"]
        if len(results) != 1:
            chain_missing.append("explicit_unique_terminal_result")
    return {"decision": root.to_dict(), "nodes": sub_nodes, "edges": sub_edges,
            "policy_basis": root.label, "missing": missing,
            "strict_chain_complete": not chain_missing, "strict_chain_missing": chain_missing,
            "acceptance_note": "graph structure is diagnostic; independent raw-record reference verification is required"}


def localization_stats(graph: ProvenanceGraph) -> dict:
    """Localization denominators for G2-A05/A06.

    network_op_user_attribution counts every network operation node:
    observed = a principal is reachable over observed edges; possible_single
    / possible_ambiguous = only window-correlation edges exist (ambiguous
    windows never name a user); unknown = no attribution edge at all. The
    denominator is all network_op nodes — the note keeps the audience from
    reading these numbers as shares of denials.
    """
    levels = {level: 0 for level in EDGE_LEVELS}
    for edge in graph.edges.values():
        levels[edge.level] += 1
    buckets = {"observed": 0, "possible_single": 0, "possible_ambiguous": 0, "unknown": 0}
    for node in graph.nodes.values():
        if node.kind != "network_op":
            continue
        if _observed_reachable(graph, node.node_id, ("principal",)):
            buckets["observed"] += 1
            continue
        incoming = [edge for edge in graph.edges.values()
                    if edge.target == node.node_id and edge.kind == KIND_TOOL_CALL_TO_NETWORK_OP]
        possible = [edge for edge in incoming if edge.level == "possible"]
        if any("ambiguity=" in edge.note for edge in possible):
            buckets["possible_ambiguous"] += 1
        elif possible:
            buckets["possible_single"] += 1
        else:
            buckets["unknown"] += 1
    return {
        "edges_by_level": levels,
        "nodes_unknown": sum(1 for node in graph.nodes.values()
                             if node.observation_status == "unknown"),
        "network_op_user_attribution": buckets,
        "coverage_note": ("denominator for network_op_user_attribution is every network_op node in "
                          "the graph; ambiguous windows and missing timestamps stay unknown and "
                          "never inherit the nearest principal (G2-A05/A06)"),
    }
