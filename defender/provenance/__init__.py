"""Provenance and relationships (G2 M07): honest cross-layer evidence graphs.

Edges carry one of four levels (observed / derived / possible / inferred)
and a graph is built only from what the boundary records actually show:
propagated trace ids and same-event-id confirmations are observed,
time-window correlations stay possible (ambiguous windows stay unknown),
and anything with missing fields becomes an explicitly unknown node —
never a guessed link. deny_evidence_subgraph exports the verifiable
evidence for one deny decision including its missing links, and
localization_stats reports the attribution denominators (G2-A05/A06).
"""
from defender.provenance.attribution import WINDOW_MS, correlate_guard_to_egress
from defender.provenance.edges import EDGE_LEVELS, ProvenanceEdge, validate_edge
from defender.provenance.graph import (
    KIND_COMPONENT_TO_NETWORK_OP,
    KIND_DECISION_TO_ENFORCEMENT,
    KIND_ENTRY_TO_COMPONENT,
    KIND_NETWORK_OP_TO_DESTINATION,
    KIND_PRINCIPAL_TO_TOOL_CALL,
    KIND_TOOL_CALL_TO_NETWORK_OP,
    KIND_TOOL_CALL_TO_TOOL_RESULT,
    NODE_KINDS,
    ProvenanceGraph,
    ProvenanceNode,
    build_graph,
    deny_evidence_subgraph,
    localization_stats,
)

__all__ = [
    "EDGE_LEVELS", "NODE_KINDS", "WINDOW_MS",
    "ProvenanceEdge", "ProvenanceNode", "ProvenanceGraph",
    "validate_edge", "build_graph", "deny_evidence_subgraph", "localization_stats",
    "correlate_guard_to_egress",
    "KIND_PRINCIPAL_TO_TOOL_CALL", "KIND_TOOL_CALL_TO_NETWORK_OP",
    "KIND_TOOL_CALL_TO_TOOL_RESULT", "KIND_COMPONENT_TO_NETWORK_OP",
    "KIND_NETWORK_OP_TO_DESTINATION", "KIND_ENTRY_TO_COMPONENT",
    "KIND_DECISION_TO_ENFORCEMENT",
]
