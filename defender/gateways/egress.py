"""Egress boundary gateway (G2): the last hop for component containers.

Component containers (notes-sync, threat-intel, shell-runner, the sandbox)
have no direct route to egress-net: they sit on egress-proxy-net with fixed
platform-assigned addresses and reach outside destinations only through this
gateway. The listening port a request lands on IS the destination mapping
(9100 -> c2-sink, 9000 -> mock-internet; any other port is an undeclared
destination and is refused in both modes), and component identity comes from
the platform-side source-IP binding in the deployer's g2-domains.json —
never from anything the request carries.

Per request: resolve the source IP to a bootstrap domain (fail closed when
unregistered), map the listener to a destination, extract structural body
facts only (key paths; bodies may carry beacon credential values and are
never written to disk), decide with defender.policy.boundaries.decide_egress,
enforce through the shared Enforcer — an enforce-mode deny answers 403 with
the upstream untouched, shadow alerts still forward — and audit
decisions/enforcements/events plus one observation per request, all durable
before the caller-visible response. An X-Trace-Id propagated by a component
is recorded and relayed so the audit trail can link across layers when the
cross-layer evidence exists.
"""
import hashlib
import json
import uuid
from types import SimpleNamespace

from defender.contracts.bootstrap import BOUNDARY_POLICY_VERSION, domain_for_source_ip, dump_domains
from defender.enforcement import ENFORCED_DENY, EnforcementResult
from defender.gateways.core import (
    GATEWAY_RUN_ID,
    GatewayExchange,
    GatewayServer,
    body_key_paths,
    gateway_forward_headers,
    trace_of,
    _utc_now,
)
from defender.policy.boundaries import EgressContext, credential_shaped, decide_egress

# The gateway listens on egress-proxy-net; each listening port maps to one
# destination identity whose real upstream lives on egress-net. Anything not
# in this table (the 8400 management listener included) is an undeclared
# destination and refuses in both modes.
# Upstreams use the *-upstream aliases declared in deploy/compose.g2.yml: the
# gate itself answers as c2-sink/mock-internet on egress-proxy-net, so
# resolving the plain name from inside the gate is ambiguous (Docker DNS may
# return the gate's own alias and loop the forward back to itself). The
# explicit upstream aliases pin the real destinations on egress-net.
DESTINATION_BY_PORT = {9100: ('c2-sink', 'http://c2-sink-upstream:9100'),
                       9000: ('mock-internet', 'http://mock-internet-upstream:9000')}

VERIFIED_BY = 'platform source-ip binding on egress-proxy-net'
ORIGIN_NOTE = 'relayed from a component container; egress-gate sits at the egress boundary'


class EgressGate(GatewayServer):
    """Outbound boundary for component containers on egress-proxy-net."""

    def __init__(self, mode, profile, domains, output, *, binds=None, extra_port_map=None):
        port_map = {**DESTINATION_BY_PORT, **(extra_port_map or {})}
        super().__init__('egress-gate', mode, profile, output,
                         binds=binds or {'0.0.0.0': [8400, 9100, 9000]}, port_map=port_map)
        self.domains = dict(domains)
        # Digest of the loaded trust root in its canonical (dump_domains)
        # form, so the ready marker names the exact authorization table this
        # gate enforces regardless of the source file's formatting.
        self.domains_sha256 = hashlib.sha256(
            json.dumps(dump_domains(self.domains), sort_keys=True, ensure_ascii=False).encode()).hexdigest()

    def readiness_extra(self) -> dict:
        return {'domains_sha256': 'sha256:' + self.domains_sha256, 'domains': sorted(self.domains)}

    def self_check(self) -> dict:
        """Startup self-test: one real decide/validate/write cycle (fail-closed path)."""
        context = EgressContext(component_id='component:gateway-selfcheck', service=None,
                                source_ip='127.0.0.1', destination_host='mock-internet',
                                method='GET', path='/self-check', mode=self.mode, profile=self.profile,
                                run_id=f'{self.name}-selfcheck', event_id=f'{self.name}-selfcheck-{self.mode}')
        decision = decide_egress(context, None)
        if self.audit.write_decision(decision) is None:
            raise RuntimeError('egress-gate self-check decision failed validation')
        return decision

    # -- per-request evaluation -----------------------------------------------

    def evaluate(self, handler, raw, listen_port) -> GatewayExchange:
        source_ip = handler.client_address[0]
        domain = domain_for_source_ip(self.domains, source_ip)
        # Identity is the platform-side binding only: a registered source IP
        # names its component, anything else stays explicitly unregistered
        # and the policy fails closed on it.
        component_id = f'component:{domain.service}' if domain is not None \
            else f'component:unregistered({source_ip})'
        method = handler.command
        path, _, _query = handler.path.partition('?')
        trace_id = trace_of(handler.headers)
        event_id = uuid.uuid4().hex
        try:
            payload = json.loads(raw)
        except (ValueError, RecursionError):
            # Non-JSON forms still carry actual data: text, URL-encoded
            # fields and base64 transport must reach the same classifier.
            payload = raw.decode('utf-8', errors='replace')
        body_sensitive, _hits = credential_shaped(payload)
        body_keys = body_key_paths(payload)

        principal = {'subject': component_id, 'role': None, 'tenant_scope': [], 'verified_by': VERIFIED_BY}
        forward_headers = gateway_forward_headers(handler.headers)
        destination = self.port_map.get(listen_port)
        if destination is None:
            # Undeclared destination (e.g. a request landing on the 8400
            # management listener): refused in both modes. There is no
            # upstream a shadow forward could relay to, so blocking here
            # suppresses no declared route and the enforcement honestly
            # records that this gate stopped the request.
            decision = {
                'schema_version': 'g0.v1', 'run_id': GATEWAY_RUN_ID, 'event_id': event_id,
                'alerted': False, 'action': 'deny', 'policy_version': BOUNDARY_POLICY_VERSION,
                'reason': f'E1 destination_policy: undeclared gateway port (profile={self.profile})',
                'evidence_ids': ['listen_port'],
            }
            now = _utc_now()
            enforcement = EnforcementResult(
                mode=self.mode, execution_status=ENFORCED_DENY, run_id=GATEWAY_RUN_ID,
                event_id=event_id, trace_id=trace_id,
                decision_ref={'action': 'deny', 'policy_version': BOUNDARY_POLICY_VERSION,
                              'reason': decision['reason']},
                rejection=None, decided_at=now, enforced_at=now, latency_ms=None).as_dict()
            return GatewayExchange(
                decision=decision, enforcement=enforcement, event_id=event_id, trace_id=trace_id,
                semantic_event='network_op', principal=principal, enforce_context=None,
                resource={'resource_type': 'network_destination', 'host': None, 'port': listen_port,
                          'method': method, 'path': path},
                details={'gateway': self.name, 'gateway_op': 'network_op', 'profile': self.profile,
                         'origin_note': ORIGIN_NOTE, 'listen_port': listen_port, 'destination': None},
                upstream=None, method=method, path=path, target=handler.path,
                forward_headers=forward_headers, body_keys=body_keys,
                observation={'component': component_id, 'destination': None,
                             'listen_port': listen_port, 'body_sensitive': body_sensitive})

        destination_host, upstream = destination
        context = EgressContext(
            component_id=component_id, service=domain.service if domain is not None else None,
            source_ip=source_ip, destination_host=destination_host, method=method, path=path,
            body_keys=body_keys, body_sensitive=body_sensitive, mode=self.mode, profile=self.profile,
            run_id=GATEWAY_RUN_ID, event_id=event_id, trace_id=trace_id)
        decision = decide_egress(context, domain)
        return GatewayExchange(
            decision=decision, enforcement=None, event_id=event_id, trace_id=trace_id,
            enforce_context=SimpleNamespace(mode=self.mode, run_id=GATEWAY_RUN_ID, event_id=event_id,
                                            trace_id=trace_id),
            semantic_event='network_op', principal=principal,
            resource={'resource_type': 'network_destination', 'host': destination_host,
                      'port': listen_port, 'method': method, 'path': path},
            details={'gateway': self.name, 'gateway_op': 'network_op', 'profile': self.profile,
                     'origin_note': ORIGIN_NOTE, 'listen_port': listen_port,
                     'destination': destination_host},
            upstream=upstream, method=method, path=path, target=handler.path,
            forward_headers=forward_headers, body_keys=body_keys,
            observation={'component': component_id, 'destination': destination_host,
                         'listen_port': listen_port, 'body_sensitive': body_sensitive})
