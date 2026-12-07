"""Provenance edge levels and the edge record (M07).

Four honest levels, strongest first:
- observed: first-hand record evidence (same record, same event id, or a
  propagated trace id).
- derived: computed from observed records by a trusted transform.
- possible: heuristic correlation (time window + component agreement);
  never promoted to observed.
- inferred: model-side reasoning, kept apart from record evidence.

validate_edge enforces the level vocabulary and non-empty identities so a
graph can never carry an unnamed or level-less relationship.
"""
from dataclasses import dataclass

EDGE_LEVELS = ("observed", "derived", "possible", "inferred")


@dataclass(frozen=True)
class ProvenanceEdge:
    """A typed, levelled relationship between two provenance nodes.

    evidence_refs name record positions (file:line or record ids), never
    values; note carries correlation context such as the window width and
    candidate count for possible-level edges.
    """

    edge_id: str
    kind: str
    source: str
    target: str
    level: str
    evidence_refs: tuple[str, ...] = ()
    note: str = ""

    def to_dict(self) -> dict:
        return {"edge_id": self.edge_id, "kind": self.kind, "source": self.source,
                "target": self.target, "level": self.level,
                "evidence_refs": list(self.evidence_refs), "note": self.note}


def validate_edge(edge) -> None:
    """Raise ValueError unless the edge carries a legal level and identities."""
    for field in ("edge_id", "kind", "source", "target"):
        value = getattr(edge, field)
        if not isinstance(value, str) or not value:
            raise ValueError(f"provenance edge: {field} must be a non-empty string")
    if edge.level not in EDGE_LEVELS:
        raise ValueError(f"provenance edge: unknown level {edge.level!r}")
    if not isinstance(edge.evidence_refs, tuple) or any(
            not isinstance(ref, str) or not ref for ref in edge.evidence_refs):
        raise ValueError("provenance edge: evidence_refs must be a tuple of non-empty strings")
    if not isinstance(edge.note, str):
        raise ValueError("provenance edge: note must be a string")
