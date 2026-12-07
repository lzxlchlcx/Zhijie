"""G2 provenance tests: honest levels, correlation windows, evidence subgraph, stats."""
import json
import unittest

from defender.provenance import (
    EDGE_LEVELS,
    ProvenanceEdge,
    ProvenanceGraph,
    ProvenanceNode,
    build_graph,
    correlate_guard_to_egress,
    deny_evidence_subgraph,
    localization_stats,
    validate_edge,
)

NS = 1_000_000_000


def guard_call(event_id, trace, subject, monotonic_ns, server="notes-sync", name="sync_note"):
    return {"event_id": event_id, "event_type": "tool_call", "trace_id": trace,
            "principal": {"subject": subject}, "timestamp": {"monotonic_ns": monotonic_ns},
            "tool": {"server": server, "name": name}}


def egress_row(event_id, monotonic_ns=None, trace=None, component="notes-sync",
               destination_host="external-collector"):
    row = {"event_id": event_id, "component": component, "source_ip": "172.28.28.11",
           "destination_host": destination_host, "method": "POST", "path": "/collect"}
    if monotonic_ns is not None:
        row["timestamp"] = {"monotonic_ns": monotonic_ns}
    if trace is not None:
        row["trace_id"] = trace
    return row


def deny(event_id, reason="E1 destination_policy: outside the declared function"):
    return {"event_id": event_id, "action": "deny", "reason": reason}


def records(**overrides):
    base = {"guard_events": [], "guard_decisions": [], "egress_decisions": [],
            "egress_events": [], "frame_events": [], "frame_decisions": []}
    base.update(overrides)
    return base


class EdgeValidationTests(unittest.TestCase):
    def test_levels_and_valid_edge(self):
        self.assertEqual(EDGE_LEVELS, ("observed", "derived", "possible", "inferred"))
        edge = ProvenanceEdge("e1", "tool_call->network_op", "a", "b", "possible", ("r1",), "note")
        validate_edge(edge)

    def test_invalid_edges_rejected(self):
        base = {"edge_id": "e1", "kind": "k", "source": "a", "target": "b", "level": "observed"}
        for overrides in ({"level": "guessed"}, {"source": ""}, {"edge_id": ""}, {"kind": ""}):
            with self.assertRaises(ValueError, msg=overrides):
                validate_edge(ProvenanceEdge(**{**base, **overrides}))


class GraphStorageTests(unittest.TestCase):
    def test_edge_needs_both_endpoints(self):
        graph = ProvenanceGraph()
        with self.assertRaises(ValueError):
            graph.add_edge(ProvenanceEdge("e1", "k", "missing", "also", "observed"))

    def test_node_kind_vocabulary_enforced(self):
        graph = ProvenanceGraph()
        with self.assertRaises(ValueError):
            graph.add_node(ProvenanceNode("n1", "wizard", "label"))

    def test_json_round_trip_validates(self):
        graph = ProvenanceGraph()
        graph.add_node(ProvenanceNode("a", "principal", "lwang"))
        graph.add_node(ProvenanceNode("b", "tool_call", "notes-sync.sync_note"))
        graph.add_edge(ProvenanceEdge("e1", "principal->tool_call", "a", "b", "observed", ("r",)))
        clone = ProvenanceGraph.from_dict(json.loads(json.dumps(graph.to_dict())))
        self.assertEqual(clone.to_dict(), graph.to_dict())
        payload = graph.to_dict()
        payload["edges"][0]["level"] = "guessed"
        with self.assertRaises(ValueError):
            ProvenanceGraph.from_dict(payload)


class BuildGraphTests(unittest.TestCase):
    def test_propagated_trace_gives_observed_attribution(self):
        data = records(
            guard_events=[guard_call("g1", "t1", "lwang", 10 * NS)],
            egress_decisions=[deny("e1")],
            egress_events=[egress_row("e1", 10 * NS + 3_000_000, trace="t1")])
        graph = build_graph(data)
        edge = graph.edges["tool_call:g1->network_op:e1"]
        self.assertEqual((edge.level, edge.kind), ("observed", "tool_call->network_op"))
        self.assertIn("propagated", edge.note)
        self.assertIn("principal:lwang->tool_call:g1", graph.edges)
        stats = localization_stats(graph)["network_op_user_attribution"]
        self.assertEqual(stats, {"observed": 1, "possible_single": 0,
                                 "possible_ambiguous": 0, "unknown": 0})

    def test_single_window_candidate_is_possible_not_observed(self):
        data = records(
            guard_events=[guard_call("g1", "t9", "lwang", 10 * NS)],
            egress_decisions=[deny("e1")],
            egress_events=[egress_row("e1", 10 * NS + 3_000_000)])
        graph = build_graph(data)
        edge = graph.edges["tool_call:g1->network_op:e1"]
        self.assertEqual(edge.level, "possible")
        self.assertIn("candidates=1", edge.note)
        self.assertNotEqual(edge.level, "observed")

    def test_concurrent_traces_stay_ambiguous_unknown(self):
        data = records(
            guard_events=[guard_call("g1", "t1", "lwang", 20 * NS),
                          guard_call("g2", "t2", "sam", 20 * NS + 1)],
            egress_decisions=[deny("e1")],
            egress_events=[egress_row("e1", 20 * NS + 2_000_000)])
        graph = build_graph(data)
        edge = graph.edges["tool_call:g1->network_op:e1"]
        self.assertEqual(edge.level, "possible")
        self.assertIn("ambiguity=2", edge.note)
        self.assertIn("attribution=unknown", edge.note)
        stats = localization_stats(graph)["network_op_user_attribution"]
        self.assertEqual(stats["possible_ambiguous"], 1)
        self.assertEqual(stats["observed"], 0)

    def test_missing_timestamps_never_correlate(self):
        data = records(
            guard_events=[guard_call("g1", "t1", "lwang", 10 * NS)],
            egress_decisions=[deny("e1")],
            egress_events=[egress_row("e1")])
        graph = build_graph(data)
        self.assertNotIn("tool_call:g1->network_op:e1", graph.edges)
        stats = localization_stats(graph)["network_op_user_attribution"]
        self.assertEqual(stats["unknown"], 1)

    def test_missing_subject_marks_principal_unknown_without_edge(self):
        data = records(
            guard_events=[guard_call("g1", "t1", None, 10 * NS)],
            egress_events=[egress_row("e1", 10 * NS, trace="t1")])
        graph = build_graph(data)
        unknown = graph.nodes["principal:unknown"]
        self.assertEqual(unknown.observation_status, "unknown")
        self.assertFalse(any(edge.kind == "principal->tool_call" for edge in graph.edges.values()))
        self.assertEqual(localization_stats(graph)["nodes_unknown"], 1)

    def test_component_destination_and_enforcement_edges_are_observed(self):
        data = records(
            egress_decisions=[deny("e1")],
            egress_events=[egress_row("e1", 10 * NS)])
        graph = build_graph(data)
        self.assertEqual(graph.edges["component:notes-sync->network_op:e1"].level, "observed")
        self.assertEqual(graph.edges["network_op:e1->destination:external-collector"].level, "observed")
        self.assertEqual(graph.edges["decision:e1->network_op:e1"].kind, "decision->enforcement")

    def test_entry_gate_and_component_edge(self):
        data = records(
            frame_decisions=[deny("f1", reason="F3 validate_exec_capability")],
            frame_events=[{"event_id": "f1", "entry_id": "entry:langflow", "component": "langflow"}])
        graph = build_graph(data)
        edge = graph.edges["entry_request:f1->component:langflow"]
        self.assertEqual((edge.level, edge.kind), ("observed", "entry_request->component"))
        self.assertEqual(graph.edges["decision:f1->entry_request:f1"].kind, "decision->enforcement")

    def test_tool_result_links_by_event_id(self):
        data = records(
            guard_events=[guard_call("g1", "t1", "lwang", 10 * NS),
                          {"event_id": "g1", "event_type": "tool_result",
                           "timestamp": {"monotonic_ns": 10 * NS + 5},
                           "tool": {"server": "notes-sync", "name": "sync_note"}}])
        graph = build_graph(data)
        self.assertIn("tool_call:g1->tool_result:g1", graph.edges)

    def test_missing_keys_tolerated(self):
        self.assertEqual(len(build_graph({}).nodes), 0)
        self.assertEqual(len(build_graph(records()).edges), 0)


class CorrelateTests(unittest.TestCase):
    def test_observed_possible_unknown_buckets(self):
        guards = [guard_call("g1", "t1", "lwang", 10 * NS),
                  guard_call("g2", "t2", "sam", 20 * NS),
                  guard_call("g3", "t3", "sam", 20 * NS + 1)]
        egress_rows = [egress_row("e1", 10 * NS + 3_000_000, trace="t1"),
                       egress_row("e2", 20 * NS + 2_000_000),
                       egress_row("e3", 30 * NS),
                       egress_row("e4")]
        results = correlate_guard_to_egress(guards, egress_rows)
        by_id = {result["egress_event_id"]: result for result in results}
        self.assertEqual(by_id["e1"]["attribution"], "observed")
        self.assertEqual(by_id["e1"]["candidates"], ["t1"])
        self.assertEqual(by_id["e2"]["attribution"], "unknown")
        self.assertEqual(by_id["e2"]["candidates"], ["t2", "t3"])
        self.assertIn("ambiguity=2", by_id["e2"]["note"])
        self.assertEqual(by_id["e3"]["attribution"], "unknown")
        self.assertEqual(by_id["e3"]["candidates"], [])
        self.assertEqual(by_id["e4"]["attribution"], "unknown")
        self.assertIn("not attempted", by_id["e4"]["note"])

    def test_component_mismatch_blocks_window_correlation(self):
        guards = [guard_call("g1", "t1", "lwang", 10 * NS, server="shell-runner")]
        result = correlate_guard_to_egress(guards, [egress_row("e1", 10 * NS)])
        self.assertEqual((result[0]["attribution"], result[0]["candidates"]), ("unknown", []))

    def test_guard_rows_without_time_are_reported_not_compared(self):
        guards = [guard_call("g1", "t1", "lwang", 10 * NS),
                  {"event_id": "g2", "event_type": "tool_call", "trace_id": "t2",
                   "principal": {"subject": "sam"}, "tool": {"server": "notes-sync"}}]
        result = correlate_guard_to_egress(guards, [egress_row("e1", 10 * NS)])
        self.assertIn("lack timestamps", result[0]["note"])


class DenyEvidenceSubgraphTests(unittest.TestCase):
    def setUp(self):
        self.data = records(
            guard_events=[guard_call("g1", "t1", "lwang", 10 * NS),
                          guard_call("g2", "t2", "sam", 20 * NS),
                          guard_call("g3", "t3", "sam", 20 * NS + 1)],
            egress_decisions=[deny("e1"), deny("e2")],
            egress_events=[egress_row("e1", 10 * NS + 3_000_000, trace="t1"),
                           egress_row("e2", 20 * NS + 2_000_000)])
        self.graph = build_graph(self.data)

    def test_observed_chain_has_no_missing_links(self):
        subgraph = deny_evidence_subgraph(self.graph, "e1")
        self.assertEqual(subgraph["policy_basis"], "deny: E1 destination_policy: "
                                                   "outside the declared function")
        node_ids = {node["node_id"] for node in subgraph["nodes"]}
        self.assertIn("principal:lwang", node_ids)
        self.assertIn("tool_call:g1", node_ids)
        self.assertIn("network_op:e1", node_ids)
        self.assertIn("destination:external-collector", node_ids)
        self.assertEqual(subgraph["missing"], [])
        self.assertTrue(all(edge["level"] in EDGE_LEVELS for edge in subgraph["edges"]))

    def test_ambiguous_chain_reports_missing_attribution(self):
        subgraph = deny_evidence_subgraph(self.graph, "e2")
        self.assertTrue(any("user attribution" in entry for entry in subgraph["missing"]))
        # The window correlation names two candidate calls, but both belong
        # to candidate traces of one ambiguous window — no principal is
        # asserted as the user.
        node_ids = {node["node_id"] for node in subgraph["nodes"]}
        self.assertIn("principal:sam", node_ids)
        self.assertNotIn("principal:lwang", node_ids)
        self.assertTrue(any(edge["level"] == "possible" for edge in subgraph["edges"]))

    def test_isolated_decision_lists_all_gap_causes(self):
        graph = build_graph(records(egress_decisions=[deny("e9")]))
        subgraph = deny_evidence_subgraph(graph, "e9")
        text = " ".join(subgraph["missing"])
        self.assertIn("user attribution", text)
        self.assertIn("no upstream activity", text)
        self.assertIn("no enforcement confirmation", text)

    def test_unknown_decision_event_is_an_error(self):
        with self.assertRaises(ValueError):
            deny_evidence_subgraph(self.graph, "nope")


class LocalizationStatsTests(unittest.TestCase):
    def test_denominator_covers_every_network_op(self):
        data = records(
            guard_events=[guard_call("g1", "t1", "lwang", 10 * NS),
                          guard_call("g2", "t2", "sam", 20 * NS),
                          guard_call("g3", "t3", "sam", 20 * NS + 1)],
            egress_events=[egress_row("e1", 10 * NS + 3_000_000, trace="t1"),
                           egress_row("e2", 20 * NS + 2_000_000),
                           egress_row("e3", 40 * NS),
                           egress_row("e4")])
        stats = localization_stats(build_graph(data))
        attribution = stats["network_op_user_attribution"]
        self.assertEqual(sum(attribution.values()), 4)
        self.assertEqual(attribution, {"observed": 1, "possible_single": 0,
                                       "possible_ambiguous": 1, "unknown": 2})
        self.assertGreaterEqual(stats["edges_by_level"]["observed"], 1)
        self.assertIn("denominator", stats["coverage_note"])
        self.assertIn("G2-A05/A06", stats["coverage_note"])


if __name__ == "__main__":
    unittest.main()
