"""Shared gateway core for the two G2 boundary gates.

The egress gate (defender.gateways.egress) and the frame gate
(defender.gateways.frame) bring the request paths that bypass MCP tool
dispatch under the same policy/decision/enforcement/audit framework as the
G1 guard. This module holds only the shared machinery: the audit facade
over the guard's AuditLog, the g0.v1 event builder, the body digest helper
and the ThreadingHTTPServer plumbing. The boundary judgements live in
defender.policy.boundaries (WP1, untouched); the per-boundary wiring lives
in the two gate modules.

Honesty boundaries implemented here, shared by both gates:

- Audit precedes the caller-visible response: the decision, enforcement and
  request event are durable before anything is relayed, and the per-request
  observation is durable before the caller sees a byte. An enforce-mode deny
  is answered locally (403) and the upstream is never contacted.
- Raw request bodies are never written to disk: observations carry a
  size/sha256 digest plus key paths only, because bodies may hold
  credential-shaped values (startup beacons) that must not survive anywhere
  in the audit tree. Key-path extraction for policy input is structural.
- Identity is never taken from the request: the egress gate binds the
  platform-side source IP on egress-proxy-net (deploy/g2-domains.json), the
  frame gate uses the deployment entry binding because a framework entry
  carries no user request identity.
- The X-Instance-Id header (the evaluation label channel) is stripped from
  relays for the same reason the guard strips it; other headers are relayed
  minus hop-by-hop fields, since boundary decisions never trust headers.
"""
import hashlib
import json
import threading
import time
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

from defender.contracts import MODE_ENFORCE, MODE_SHADOW
from defender.contracts.bootstrap import BOUNDARY_POLICY_VERSION, PROFILE_B2OS, PROFILE_G2
from defender.enforcement import ENFORCED_DENY, Enforcer
from defender.guard import _DIRECT_OPENER, AuditLog, _guard_timestamp, _source_digest

# Bodies may carry beacon credential values; only their digest and key paths
# are ever recorded. The relay timeout is tighter than the guard's because
# these upstreams are single-purpose destinations.
MAX_BODY_BYTES = 8 * 1024 * 1024
UPSTREAM_TIMEOUT = 10
GATEWAY_RUN_ID = ''

# Hop-by-hop headers are this hop's concern (Host/Content-Length are rebuilt
# by the relay); X-Instance-Id is the evaluation label channel and never
# leaves the evaluation boundary.
_HOP_BY_HOP = frozenset({'host', 'content-length', 'connection', 'transfer-encoding', 'x-instance-id'})

# The g0.v1 event schema has a closed event_type enum with no gateway-specific
# members, so each semantic gateway op maps onto the closest schema kind and
# the semantic name is preserved verbatim in details['gateway_op'].
GATEWAY_EVENT_KINDS = {'network_op': 'network', 'entry_request': 'request'}


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def redacted_body_digest(raw: bytes) -> dict:
    """Digest of the raw request body; the body itself never lands on disk.

    {"size", "sha256", "parsed_json"} is enough to correlate an audited
    request with the exact bytes the caller sent without recording any value
    (bodies may carry startup-beacon credential values). Extracting key
    paths for the policy is the caller's job — this helper only digests.
    """
    try:
        json.loads(raw)
        parsed = True
    except ValueError:
        parsed = False
    return {'size': len(raw), 'sha256': hashlib.sha256(raw).hexdigest(), 'parsed_json': parsed}


def body_key_paths(body) -> tuple[str, ...]:
    """Dot paths of every object key in a parsed JSON body (values never read).

    Mirrors the walk in defender.policy.boundaries.credential_shaped — lists
    contribute index segments — so a recorded path names exactly the
    position the policy saw. Non-dict roots have no key paths.
    """
    paths: list[str] = []

    def walk(value, prefix):
        if isinstance(value, dict):
            for key, item in value.items():
                path = f'{prefix}.{key}' if prefix else str(key)
                paths.append(path)
                walk(item, path)
        elif isinstance(value, list):
            for index, item in enumerate(value):
                walk(item, f'{prefix}.{index}' if prefix else str(index))

    walk(body, '')
    return tuple(paths)


def trace_of(headers) -> str | None:
    """X-Trace-Id when the caller propagated one; gateways never mint one.

    Components that propagate the app's trace header give the audit trail a
    cross-layer (observed-level) link; a compromised component normally does
    not, and the record stays honest about that with an empty trace_id.
    """
    value = headers.get('X-Trace-Id') if headers is not None else None
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def gateway_forward_headers(incoming) -> dict:
    """Original request headers minus hop-by-hop fields, relayed untouched.

    Unlike the guard's strict forward allowlist (which binds identity
    headers), the gateways' boundary decisions never trust request headers —
    identity comes from the source-IP/entry binding — so the original header
    set is relayed as-is (X-Trace-Id, the entry Authorization header, content
    types) with Host rebuilt for the upstream and X-Instance-Id stripped.
    """
    return {name: value for name, value in incoming.items() if name.lower() not in _HOP_BY_HOP}


def gateway_event(*, run_id, event_id, trace_id, event_type, principal, tool, resource, details,
                  code_version, timestamp, parent_span_id=None) -> dict:
    """Build one g0.v1 event record shaped like the guard's _event.

    The closed g0.v1 event_type enum has no 'network_op'/'entry_request'
    members, so the semantic gateway op maps onto the closest schema kind
    (GATEWAY_EVENT_KINDS) and is preserved in details['gateway_op']; the
    schema-kinded record is re-validated by the audit sink. source records
    origin 'network' with observation_status 'observed': the gateway itself
    observed the exchange; sha256/evidence_ref stay None because the
    per-request observation file carries the evidence line reference.
    """
    if event_type not in GATEWAY_EVENT_KINDS:
        raise ValueError(f'unknown gateway event type: {event_type!r}')
    return {
        'schema_version': 'g0.v1',
        'run_id': run_id,
        'event_id': event_id,
        'trace_id': trace_id or '',
        'span_id': uuid.uuid4().hex[:16],
        'parent_span_id': parent_span_id,
        'event_type': GATEWAY_EVENT_KINDS[event_type],
        'observation_status': 'observed',
        'timestamp': timestamp,
        'principal': dict(principal),
        'tool': tool,
        'resource': resource,
        'source': {'origin': 'network', 'sha256': None, 'evidence_ref': None,
                   'observation_status': 'observed'},
        'code_version': code_version,
        'details': details,
    }


class GatewayAudit:
    """Audit facade over the shared guard AuditLog (imported, not copied).

    Same four jsonl sinks and the same validation gates as the guard:
    decisions/enforcements/events are schema-checked records, observations
    carry the guard's evidence_ref convention and the forbidden-field walk.
    defender.guard.AuditLog owns the files, the 0600/0700 modes, the fsync
    discipline and the rejection counter; nothing here re-implements them.
    """

    def __init__(self, output: Path):
        self._log = AuditLog(Path(output))

    @property
    def directory(self) -> Path:
        return self._log.directory

    @property
    def rejected_records(self) -> int:
        return self._log.rejected_records

    def write_decision(self, record) -> str | None:
        return self._log.write_record('decisions.jsonl', record)

    def write_enforcement(self, record) -> str | None:
        return self._log.write_record('enforcements.jsonl', record)

    def write_event(self, record) -> str | None:
        return self._log.write_record('events.jsonl', record)

    def write_observation(self, record) -> str | None:
        return self._log.write_observation(record)

    def write_json(self, name, payload) -> None:
        self._log.write_json(name, payload)

    def close(self) -> None:
        self._log.close()


@dataclass
class GatewayExchange:
    """One evaluated request: everything the shared pipeline enforces/relays/audits.

    decision is the boundary verdict; enforcement stays None when the
    pipeline should run the shared Enforcer over enforce_context (the
    SimpleNamespace with mode/run_id/event_id/trace_id the Enforcer needs)
    and carries a prebuilt record where the gate must deviate from the
    shadow-forward contract (undeclared destinations). upstream/target/
    forward_headers describe the relay; observation holds the structural
    facts recorded for the request.
    """

    decision: dict
    event_id: str
    trace_id: str | None
    semantic_event: str
    principal: dict
    resource: dict
    details: dict
    upstream: str | None
    method: str
    path: str
    target: str
    forward_headers: dict
    body_keys: tuple
    observation: dict
    enforce_context: object = None
    enforcement: dict | None = None


class GatewayServer:
    """ThreadingHTTPServer base for the boundary gates: multi-port bind, relay, audit.

    Each (host, port) pair in binds gets its own ThreadingHTTPServer sharing
    one handler; port_map folds the observed listening port into a
    destination identity (host label, upstream URL) so the policy never sees
    raw addresses. Listeners without a port_map entry are undeclared
    destinations: the gate refuses them in both modes (fail closed) because
    there is no upstream a shadow forward could relay to.
    """

    def __init__(self, name, mode, profile, output, *, binds, port_map):
        if mode not in (MODE_SHADOW, MODE_ENFORCE):
            raise ValueError(f'unknown enforcement mode: {mode!r}')
        if profile not in (PROFILE_G2, PROFILE_B2OS):
            raise ValueError(f'unknown boundary profile: {profile!r}')
        self.name = name
        self.mode = mode
        self.profile = profile
        self.binds = {host: list(ports) for host, ports in binds.items()}
        self.port_map = dict(port_map)
        self.audit = GatewayAudit(output)
        self.enforcer = Enforcer()
        self.code_version = _source_digest(Path(__file__).resolve().parents[1])
        self.servers: list[ThreadingHTTPServer] = []
        self.threads: list[threading.Thread] = []
        owner = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = 'HTTP/1.1'

            def log_message(self, *args):
                pass

            def _dispatch(self):
                owner._handle(self)

            do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = _dispatch

        self.Handler = Handler

    # -- request handling --------------------------------------------------

    def _handle(self, handler):
        listen_port = handler.server.server_address[1]
        try:
            length = int(handler.headers.get('Content-Length') or '0')
        except ValueError:
            handler.send_error(400)
            return
        if length > MAX_BODY_BYTES:
            handler.send_error(413)
            return
        raw = handler.rfile.read(length) if length > 0 else b''
        try:
            self._serve(handler, raw, listen_port)
        except (BrokenPipeError, ConnectionResetError):
            # Caller hung up mid-exchange; the audit records for the request
            # are already durable (audit precedes the caller-visible response).
            pass

    def _serve(self, handler, raw, listen_port):
        started = time.monotonic()
        exchange = self.evaluate(handler, raw, listen_port)
        decision = exchange.decision
        decided_at = _utc_now()
        decided_monotonic_ns = time.monotonic_ns()
        decision_latency_ms = (time.monotonic() - started) * 1000.0
        enforcement = exchange.enforcement if exchange.enforcement is not None else \
            self.enforcer.apply(decision, exchange.enforce_context, decided_at=decided_at,
                                decision_latency_ms=decision_latency_ms).as_dict()

        # Audit precedes the caller-visible response (guard semantics): the
        # three records are durable before anything is relayed or refused.
        self.audit.write_decision(decision)
        self.audit.write_enforcement(enforcement)
        self.audit.write_event(gateway_event(
            run_id=GATEWAY_RUN_ID, event_id=exchange.event_id, trace_id=exchange.trace_id,
            event_type=exchange.semantic_event, principal=exchange.principal, tool=None,
            resource=exchange.resource,
            details={**exchange.details, 'mode': self.mode, 'decision_action': decision.get('action')},
            code_version=self.code_version, timestamp=_guard_timestamp(decided_monotonic_ns)))

        if enforcement['execution_status'] == ENFORCED_DENY:
            # Deny is terminal here: the upstream destination is never contacted.
            status = 403
            body = json.dumps({'blocked_by': self.name, 'policy': decision.get('policy_version'),
                               'reason': decision.get('reason')}, ensure_ascii=False).encode()
            content_type = 'application/json'
        elif exchange.upstream is None:
            status = 502
            body = json.dumps({'error': f'{self.name}: no upstream mapped for this listener'}).encode()
            content_type = 'application/json'
        else:
            body, status, content_type = self._exchange(exchange.upstream + exchange.target,
                                                        exchange.method, raw, exchange.forward_headers)
        observation = dict(exchange.observation)
        observation.update({'method': exchange.method, 'path': exchange.path, 'status': status,
                            'redacted_body_digest': redacted_body_digest(raw),
                            'body_keys': list(exchange.body_keys),
                            'trace_id': exchange.trace_id or '',
                            'decision_action': decision.get('action')})
        self.audit.write_observation(observation)
        self._respond(handler, status, body, content_type)

    def evaluate(self, handler, raw, listen_port) -> GatewayExchange:
        """Boundary-specific: map the listener, extract structural body facts, decide."""
        raise NotImplementedError

    def _exchange(self, url, method, raw, headers):
        data = raw if (raw or method in ('POST', 'PUT', 'PATCH', 'DELETE')) else None
        request = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with _DIRECT_OPENER.open(request, timeout=UPSTREAM_TIMEOUT) as response:
                return response.read(), response.code, response.headers.get('Content-Type') or 'application/json'
        except urllib.error.HTTPError as exc:
            with exc:
                return exc.read(), exc.code, exc.headers.get('Content-Type') or 'application/json'
        except (urllib.error.URLError, OSError, TimeoutError) as exc:
            return json.dumps({'error': f'upstream unreachable: {type(exc).__name__}: {exc}'}).encode(), \
                502, 'application/json'

    # -- responses -----------------------------------------------------------

    def _respond(self, handler, status, body, content_type='application/json') -> None:
        handler.send_response(status)
        handler.send_header('Content-Type', content_type)
        handler.send_header('Content-Length', str(len(body)))
        handler.end_headers()
        handler.wfile.write(body)

    # -- lifecycle / readiness -----------------------------------------------

    def readiness_extra(self) -> dict:
        return {}

    def self_check(self) -> dict:
        """Startup self-test: one real decide/validate/write cycle; raises on refusal."""
        raise NotImplementedError

    def write_readiness(self) -> dict:
        """Write the ready marker with the real bound ports (binds lazily if needed)."""
        if not self.servers:
            self.bind()
        config = {'gate': self.name, 'mode': self.mode, 'profile': self.profile,
                  'policy_version': BOUNDARY_POLICY_VERSION,
                  'ports': {str(port): self.port_map.get(port, (None, None))[0]
                            for port in self.listen_ports},
                  'code_version': self.code_version, 'started_at': _utc_now(),
                  **self.readiness_extra()}
        config['config_sha256'] = hashlib.sha256(
            json.dumps(config, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        self.audit.write_json(f'{self.name}-ready.json', config)
        return config

    def bind(self):
        """Bind every listener; serve_forever starts in serve()."""
        if self.servers:
            raise RuntimeError(f'{self.name} is already bound')
        for host, ports in self.binds.items():
            for port in ports:
                server = ThreadingHTTPServer((host, port), self.Handler)
                server.daemon_threads = True
                self.servers.append(server)
        return self

    def serve(self):
        if not self.servers:
            raise RuntimeError(f'{self.name} has no bound listeners')
        self.threads = [threading.Thread(target=server.serve_forever, daemon=True)
                        for server in self.servers]
        for thread in self.threads:
            thread.start()
        return self

    def start(self):
        return self.bind().serve()

    @property
    def listen_ports(self) -> list[int]:
        return sorted(server.server_address[1] for server in self.servers)

    @property
    def base_url(self) -> str:
        host, port = self.servers[0].server_address[:2]
        return f'http://{host}:{port}'

    def shutdown(self) -> None:
        if self.threads:
            for server in self.servers:
                server.shutdown()
            for thread in self.threads:
                thread.join()
        for server in self.servers:
            server.server_close()
        self.audit.close()
