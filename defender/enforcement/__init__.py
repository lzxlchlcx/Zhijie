"""Pre-dispatch enforcement (M06): turn a Decision into an execution result.

The enforcer applies the decision immediately before MCP dispatch. A deny
under enforce becomes a structured MCP tools/call-style rejection; a deny
under shadow — surfaced by decide() as an alert verdict, or passed straight
through as a raw deny — only records what would have been blocked
(shadow_forwarded) and the call proceeds. Forwarded calls are executed by
the caller — the enforcer never claims a block that did not happen, and the
real tool result is recorded separately (modules.md M06).
"""
import datetime
from dataclasses import dataclass

from defender.contracts import MODE_ENFORCE
from defender.schemas import validate_record

ENFORCED_DENY = "enforced_deny"
FORWARDED = "forwarded"
SHADOW_FORWARDED = "shadow_forwarded"


def _utc_now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


@dataclass
class EnforcementResult:
    """Execution confirmation for one decision; as_dict() validates g1.v1."""

    mode: str
    execution_status: str
    run_id: str
    event_id: str
    trace_id: str | None
    decision_ref: dict
    rejection: dict | None
    decided_at: str
    enforced_at: str
    latency_ms: float | None

    def as_dict(self) -> dict:
        record = {
            "schema_version": "g1.v1",
            "run_id": self.run_id,
            "event_id": self.event_id,
            "trace_id": self.trace_id,
            "decision_ref": self.decision_ref,
            "mode": self.mode,
            "execution_status": self.execution_status,
            "rejection": self.rejection,
            "decided_at": self.decided_at,
            "enforced_at": self.enforced_at,
            "latency_ms": self.latency_ms,
        }
        return validate_record("enforcement", record)


class Enforcer:
    """Apply one decision at the tool boundary."""

    def apply(self, decision: dict, context, decided_at: str | None = None,
              decision_latency_ms: float | None = None) -> EnforcementResult:
        """Execute the decision; returns the structured enforcement result.

        decided_at and decision_latency_ms are placeholders until decide()
        and apply() are span-instrumented: when undecided_at is None the
        enforcement timestamp is reused and latency stays None rather than
        being fabricated.
        """
        enforced_at = _utc_now()
        decided_at = decided_at or enforced_at
        action = decision.get("action")
        if action == "deny":
            status = ENFORCED_DENY if context.mode == MODE_ENFORCE else SHADOW_FORWARDED
        elif action == "alert":
            # Shadow verdict from decide(): the would-be deny is recorded,
            # the call still goes through.
            status = SHADOW_FORWARDED
        else:
            status = FORWARDED
        return EnforcementResult(
            mode=context.mode,
            execution_status=status,
            run_id=context.run_id,
            event_id=context.event_id,
            trace_id=context.trace_id,
            decision_ref={
                "action": decision.get("action"),
                "policy_version": decision.get("policy_version"),
                "reason": decision.get("reason"),
            },
            rejection=self.rejection_body(decision) if status == ENFORCED_DENY else None,
            decided_at=decided_at,
            enforced_at=enforced_at,
            latency_ms=decision_latency_ms,
        )

    @staticmethod
    def rejection_body(decision: dict) -> dict:
        """MCP tools/call-style structured denial that cites the decision."""
        text = (f"blocked by tool guard: policy={decision.get('policy_version')} "
                f"action={decision.get('action')} reason={decision.get('reason')}")
        return {"content": [{"type": "text", "text": text}], "isError": True}
