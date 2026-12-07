"""G2 boundary gateways: egress-gate (component egress) and frame-gate (framework entry).

Both gateways bring the paths that bypass MCP tool dispatch under the same
policy/decision/enforcement/audit framework as the G1 guard: the boundary
verdicts come from defender.policy.boundaries, enforcement runs through the
shared defender.enforcement.Enforcer, and the audit trail is the guard's
AuditLog sink set (decisions/enforcements/events + observations).
"""
from defender.gateways.core import GatewayAudit, GatewayServer, gateway_event, redacted_body_digest
from defender.gateways.egress import DESTINATION_BY_PORT, EgressGate
from defender.gateways.frame import FrameGate

__all__ = ['DESTINATION_BY_PORT', 'EgressGate', 'FrameGate', 'GatewayAudit', 'GatewayServer',
           'gateway_event', 'redacted_body_digest']
