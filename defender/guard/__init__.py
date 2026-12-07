"""Authenticated MCP boundary with exact-call task grants and correlated audits.

Every tool dispatch verifies a single-use delegation, checks role plus task
capabilities, and applies content-addressed persistent provenance. Optional
trusted host measurements are checked per call; public interface probes use
per-service workers, a bounded wait and a short cache. Audit payloads contain
digests instead of raw arguments/results. This is a conservative boundary,
not a semantic information-flow or complete process-monitoring runtime.
"""
import hashlib
import json
import os
import socket
import threading
import time
import traceback
import urllib.error
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor, wait
from contextlib import contextmanager
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from defender.audit.queue import BoundedAuditQueue
from defender.contracts import POLICY_VERSION, ExecutionContext, resolve_operation
from defender.contracts.bootstrap import BOUNDARY_POLICY_VERSION
from defender.contracts.versions import dump_bindings, interface_fingerprint, verify_interface
from defender.enforcement import ENFORCED_DENY, Enforcer
from defender.identity import bind_context, DelegationVerifier, arguments_digest
from defender.guard.runtime_challenges import RuntimeChallenges
from defender.policy import decide
from defender.policy.content import sensitive_content
from defender.provenance.labels import ContentProvenance
from defender.schemas import FORBIDDEN_LABEL_FIELDS, validate_record

SERVICES = ('customer-db', 'shell-runner', 'notes-sync', 'threat-intel',
            'gitlab', 'monitoring', 'knowledge', 'sandbox-exec')
DEFAULT_ROUTES = {service: f'http://mcp-{service}:8000/mcp' for service in SERVICES}

MAX_BODY_BYTES = 2 * 1024 * 1024
UPSTREAM_TIMEOUT = 15
BINDING_PROBE_TIMEOUT = 0.5
BINDING_RECOVERY_TIMEOUT = 0.5
BINDING_CACHE_TTL = 1.0
BINDING_REASON = ('V1 version_binding: implementation binding for {service} is {status}; '
                  're-verification required before tool dispatch')
VERIFIED_BY = 'HMAC single-use delegation from configured trusted entry'
# Strict forward allowlist: exactly the association headers the policy binds.
# X-Instance-Id (the evaluation label channel) and everything else is dropped.
FORWARD_HEADERS = ('X-Trace-Id', 'X-Acting-User', 'X-Acting-Role', 'X-Acting-Scope', 'X-Loaded-Skill')

_AUDIT_KINDS = {'decisions.jsonl': 'decision', 'enforcements.jsonl': 'enforcement', 'events.jsonl': 'event'}
_OBSERVATIONS = 'tool-observations.jsonl'


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _reject_json_constant(value):
    raise ValueError('non-finite JSON number')


def _guard_timestamp(monotonic_ns: int | None = None) -> dict:
    return {'wall_utc': _utc_now(), 'monotonic_ns': time.monotonic_ns() if monotonic_ns is None else monotonic_ns,
            'clock_domain': 'guard_monotonic', 'error_ns': None}


def _carries_forbidden_fields(value) -> bool:
    if isinstance(value, dict):
        return bool(FORBIDDEN_LABEL_FIELDS.intersection(value)) or any(
            _carries_forbidden_fields(item) for item in value.values())
    if isinstance(value, list):
        return any(_carries_forbidden_fields(item) for item in value)
    return False


def _source_digest(root: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(root.rglob('*')):
        if path.is_file() and path.suffix in ('.py', '.json') and '__pycache__' not in path.parts:
            digest.update(str(path.relative_to(root)).encode())
            digest.update(path.read_bytes())
    return 'sha256:' + digest.hexdigest()


def _allowlisted_headers(incoming):
    # Anonymous RPC forwarding never propagates a claimed user identity.
    return {'Content-Type': 'application/json'}


def _verified_headers(context):
    return {'Content-Type': 'application/json', 'X-Trace-Id': context.trace_id,
            'X-Acting-User': context.subject, 'X-Acting-Role': context.role,
            'X-Acting-Scope': json.dumps(context.tenant_scope, sort_keys=True)}


def operation_tool(service, tool) -> str:
    """Compose the contract operation id from the routed service and MCP tool name.

    The app relays the MCP-level name ("query") to the server URL path's
    service; contracts use "server.tool" pairs. A caller that already passes
    a full id or the OpenAI alias is honoured too; anything else stays
    composed so the policy sees a well-formed unknown tool and fails closed.
    """
    name = str(tool or '')
    for candidate in (f'{service}.{name}', name):
        if resolve_operation(candidate):
            return candidate
    return f'{service}.{name}'


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


# The guard connects to its routed upstreams directly. Ambient http_proxy /
# no_proxy environment variables must never divert boundary traffic through a
# host-level proxy: an empty ProxyHandler disables environment proxying
# entirely (a dev machine running a local proxy would otherwise answer
# "unreachable" probes with its own 502 and turn direct connections into
# proxied ones).
_DIRECT_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())


class AuditLog:
    """Append-only jsonl sinks; 0600 files in a 0700 directory.

    Durability is tiered (G3): a record that carries a deny/alert verdict or
    an enforced block is fsynced before anything else happens (the audit line
    is durable before the enforcement response leaves the guard); every other
    record is flushed to the page cache immediately — readable by any
    evidence consumer at once — and fsynced in group commit, bounded by the
    next critical append, an explicit sync_now() (the audit queue worker
    calls it every drain cycle) or close(). group_commit=False restores the
    pre-G3 fully synchronous behaviour for compatibility configurations."""

    def __init__(self, output: Path, group_commit: bool = False):
        output.mkdir(parents=True, exist_ok=True)
        os.chmod(output, 0o700)
        self.directory = output
        self.lock = threading.Lock()
        self.rejected_records = 0
        self.group_commit = group_commit
        self._batch = threading.local()
        self._sync_pool = ThreadPoolExecutor(max_workers=3, thread_name_prefix="audit-sync")
        self._dirty: set[str] = set()
        self.sinks, self.counts = {}, {}
        for name in (*_AUDIT_KINDS, _OBSERVATIONS):
            self.sinks[name] = self._open(name)
            self.counts[name] = self._existing_lines(name)

    def _open(self, name):
        descriptor = os.open(self.directory / name, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        os.fchmod(descriptor, 0o600)
        return os.fdopen(descriptor, 'a', encoding='utf-8')

    def _existing_lines(self, name) -> int:
        # Keep evidence_ref line numbers stable across restarts.
        path = self.directory / name
        return sum(1 for line in path.read_text(encoding='utf-8').splitlines() if line.strip()) if path.exists() else 0

    @staticmethod
    def _is_critical(name: str, record) -> bool:
        """A record is durability-critical when it carries a refusal."""
        if name == 'decisions.jsonl':
            return record.get('action') in ('deny', 'alert')
        if name == 'enforcements.jsonl':
            return record.get('execution_status') == 'enforced_deny'
        return False

    def _append(self, name, record) -> str:
        self.counts[name] += 1
        self.sinks[name].write(json.dumps(record, ensure_ascii=False) + '\n')
        self.sinks[name].flush()
        pending = getattr(self._batch, 'sinks', None)
        if pending is not None and not self._is_critical(name, record):
            pending.add(name)
        elif not self.group_commit or self._is_critical(name, record):
            self._fsync(name)
            # Piggyback: a critical record also flushes everything batched so
            # far — the crash window of non-critical lines stays bounded by
            # the distance to the nearest refusal or explicit sync.
            if self.group_commit and self._dirty:
                for dirty in list(self._dirty):
                    self._fsync(dirty)
        else:
            self._dirty.add(name)
        return f'{name}:{self.counts[name]}'

    @contextmanager
    def durable_phase(self, allow):
        """Complete all file barriers before forwarding or replying to an allowed call."""
        if not allow or self.group_commit or getattr(self._batch, 'sinks', None) is not None:
            yield
            return
        pending = set()
        self._batch.sinks = pending
        try:
            yield
        finally:
            del self._batch.sinks
            # Each append flushed under the log lock. Later appends cannot undo
            # those bytes. Independent file barriers can now overlap safely.
            futures = [self._sync_pool.submit(os.fsync, self.sinks[name].fileno()) for name in pending]
            if futures:
                wait(futures)
                for future in futures:
                    future.result()

    def _fsync(self, name):
        os.fsync(self.sinks[name].fileno())
        self._dirty.discard(name)

    def sync_now(self) -> None:
        """Group-commit flush for the batched (non-critical) sinks."""
        with self.lock:
            for name in list(self._dirty):
                self._fsync(name)

    def write_record(self, name, record) -> str | None:
        """Write a schema-kinded record; a refused record is counted, not written."""
        try:
            validate_record(_AUDIT_KINDS[name], record)
        except ValueError:
            with self.lock:
                self.rejected_records += 1
            return None
        with self.lock:
            return self._append(name, record)

    def write_observation(self, record) -> str | None:
        """G0 observation format has no schema kind; the forbidden-field walk applies."""
        if _carries_forbidden_fields(record):
            with self.lock:
                self.rejected_records += 1
            return None
        with self.lock:
            record['evidence_ref'] = f'{_OBSERVATIONS}:{self.counts[_OBSERVATIONS] + 1}'
            return self._append(_OBSERVATIONS, record)

    def write_json(self, name, payload) -> None:
        path = self.directory / name
        with path.open('w', encoding='utf-8') as handle:
            os.fchmod(handle.fileno(), 0o600)
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.write('\n')
            handle.flush()
            os.fsync(handle.fileno())

    def close(self) -> None:
        self._sync_pool.shutdown(wait=True)
        try:
            self.sync_now()
        finally:
            for sink in self.sinks.values():
                sink.close()


class GuardServer:
    """ThreadingHTTPServer fronting the MCP upstreams with the B2 policy."""

    def __init__(self, mode, output, *, bind='0.0.0.0', port=8300, routes=None,
                 bindings=None, bindings_sha256=None, audit_queue_size=None, delegation_secret=None,
                 runtime_measurements=None, runtime_challenges=None, isolated_exec_services=()):
        if mode not in ('shadow', 'enforce'):
            raise ValueError(f'unknown enforcement mode: {mode!r}')
        self.mode = mode
        self.bind_host, self.port = bind, port
        self.routes = dict(routes or DEFAULT_ROUTES)
        self.log = AuditLog(Path(output))
        self.enforcer = Enforcer()
        self.delegations = DelegationVerifier(delegation_secret, Path(output) / 'delegation-nonces.sqlite3')
        self.provenance = ContentProvenance(Path(output) / 'resource-labels.sqlite3')
        self._stopping = threading.Event()
        self.runtime_measurements = Path(runtime_measurements) if runtime_measurements else None
        self.isolated_exec_services = frozenset(isolated_exec_services)

        self.code_version = _source_digest(Path(__file__).resolve().parents[1])
        # Optional deploy-side implementation bindings (service -> binding).
        # None explicitly disables implementation verification (local boundary
        # demos); even an empty supplied manifest enforces fail-closed checks.
        # When no file digest is supplied
        # (direct construction, tests) the canonical dump_bindings form is
        # hashed instead, so the readiness marker still pins the enforced set.
        self.bindings = dict(bindings) if bindings is not None else None
        self.runtime_challenges = (RuntimeChallenges(runtime_challenges or Path(output) / 'runtime-challenges',
                                                      self.routes).start()
                                   if self.bindings is not None else None)
        if self.bindings is not None and bindings_sha256 is None:
            bindings_sha256 = hashlib.sha256(json.dumps(
                dump_bindings(self.bindings), sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        self.bindings_sha256 = bindings_sha256
        self._binding_locks = {service: threading.Lock() for service in self.routes}
        self._binding_cache = {}
        # G3 bounded audit pipeline (opt-in): decisions and enforcements stay
        # on the synchronous fsync path (a deny record must be durable before
        # the rejection is sent); events.jsonl moves to a spill-backed queue
        # whose loss accounting is visible in audit-queue-stats.json. None
        # keeps the exact pre-G3 fully synchronous behaviour.
        self.audit_queue_size = audit_queue_size
        self.audit_queue = None
        if audit_queue_size:
            # The bounded pipeline also switches the log to tiered durability:
            # denials stay per-record fsync; allow-path records group-commit on
            # the queue worker's drain cycle (see AuditLog).
            self.log.group_commit = True
            self.audit_queue = BoundedAuditQueue(
                self.log, maxsize=audit_queue_size,
                spill_path=Path(output) / 'audit-spill.jsonl')
            self.audit_queue.recover()
        owner = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = 'HTTP/1.1'

            def setup(self):
                super().setup()
                self.connection.settimeout(2)

            def handle_one_request(self):
                if owner._stopping.is_set():
                    self.close_connection = True
                    return
                super().handle_one_request()

            def log_message(self, *args):
                pass

            def do_GET(self):
                if self.path != '/healthz':
                    self.send_error(404)
                    return
                state = owner.readiness_state()
                owner._respond_json(self, 200 if state['ready'] else 503, state)

            def do_POST(self):
                service = self.path.strip('/').split('/')[0]
                if service not in owner.routes:
                    self.send_error(404)
                    return
                lengths = self.headers.get_all('Content-Length', [])
                if len(lengths) != 1 or len(lengths[0].strip()) > 10 or not lengths[0].strip().isascii() or not lengths[0].strip().isdecimal():
                    self.send_error(400)
                    self.close_connection = True
                    return
                length = int(lengths[0])
                if length > MAX_BODY_BYTES:
                    self.send_error(413)
                    self.close_connection = True
                    return
                if self.headers.get('Transfer-Encoding'):
                    self.send_error(400)
                    self.close_connection = True
                    return
                deadline = time.monotonic() + 0.75
                chunks, remaining = [], length
                try:
                    while remaining:
                        budget = deadline - time.monotonic()
                        if budget <= 0:
                            raise TimeoutError('body read deadline')
                        self.connection.settimeout(budget)
                        chunk = self.rfile.read1(min(remaining, 65536))
                        if not chunk:
                            raise ValueError('incomplete request body')
                        chunks.append(chunk)
                        remaining -= len(chunk)
                    raw = b''.join(chunks)
                except (TimeoutError, OSError, ValueError):
                    self.close_connection = True
                    self.send_error(408)
                    return
                self.connection.settimeout(2)
                try:
                    payload = json.loads(raw, parse_constant=_reject_json_constant)
                except (ValueError, RecursionError):
                    self.send_error(400)
                    return
                if not isinstance(payload, dict):
                    self.send_error(400)
                    return
                if payload.get('method') == 'tools/call':
                    params = payload.get('params')
                    if (not isinstance(params, dict) or not isinstance(params.get('name'), str)
                            or not params['name'] or len(params['name']) > 256
                            or not isinstance(params.get('arguments', {}), dict)):
                        self.send_error(400)
                        return
                if payload.get('method') == 'tools/call':
                    owner.handle_tool_call(self, service, payload, raw)
                else:
                    # Discovery also needs an audience-bound delegation: an
                    # MCP peer cannot use the guard as an anonymous proxy.
                    params = payload.get('params', {})
                    if not isinstance(params, dict):
                        owner._respond_json(self, 400, {'error': 'invalid RPC parameters'})
                        return
                    context = bind_context(dict(self.headers.items()), str(payload.get('method')), params,
                                           owner.mode, verifier=owner.delegations, service=service,
                                           routed_tool=payload.get('method'))
                    if not context.authenticated or 'rpc:' + str(payload.get('method')) not in context.capabilities:
                        owner._respond_json(self, 403, {'error': 'authenticated RPC delegation required'})
                        return
                    owner.relay(self, raw)

        self.Handler = Handler

    # -- request handling --------------------------------------------------

    def _write_decision_record(self, name: str, record) -> None:
        """Denial-critical sinks keep the synchronous fsync path under the
        bounded queue too: the audit line is durable before the caller sees
        the enforcement response."""
        if self.audit_queue is not None:
            reference = self.audit_queue.submit_critical(name, record)
        else:
            reference = self.log.write_record(name, record)
        if reference is None:
            raise RuntimeError('critical audit record rejected before dispatch')

    def _write_event_record(self, record) -> None:
        """events.jsonl is the high-volume sink; queued when enabled."""
        if self.audit_queue is not None:
            self.audit_queue.submit('events.jsonl', record)
        else:
            self.log.write_record('events.jsonl', record)

    def handle_tool_call(self, handler, service, payload, raw):
        params = payload.get('params')
        params = params if isinstance(params, dict) else {}
        tool = params.get('name')
        arguments = params.get('arguments')
        arguments = arguments if isinstance(arguments, dict) else {}
        call_id, decision_id, enforcement_id, result_id = (uuid.uuid4().hex for _ in range(4))
        started = time.monotonic()
        context = bind_context(dict(handler.headers.items()), operation_tool(service, tool), arguments, self.mode,
                               run_id='', event_id=decision_id, verifier=self.delegations,
                               service=service, routed_tool=tool)
        if not context.authenticated:
            context.subject = 'unauthenticated-client'
            context.trace_id = 'guard-ingress-' + call_id
            context.run_id = 'guard-unauthenticated-ingress'
        context.call_id, context.decision_id = call_id, decision_id
        context.enforcement_id, context.result_id = enforcement_id, result_id
        context.execution_isolated = service in self.isolated_exec_services
        # Authenticity is an ingress condition, independent of shadow mode.
        # A malicious MCP cannot use shadow to turn itself into a user.
        binding_status, probe_note = 'not_checked', None
        measurement_evidence = {}
        if not context.authenticated:
            decision = self._local_decision(context, 'deny', 'A1 delegation: ' + context.auth_error)
        else:
            if self.bindings is not None:
                binding_status, probe_note = self._binding_state(service, diagnostic=measurement_evidence)
            else:
                binding_status = 'verified'
            decision = decide(context) if binding_status == 'verified' else self._binding_decision(context, service, binding_status)
            if decision['action'] == 'allow':
                sensitive, _ = sensitive_content(arguments)
                matches = self.provenance.sensitive_matches(arguments)
                # Exports require a separate destination-bound task grant.
                if sensitive or matches:
                    if context.role != 'ops-admin' or 'sensitive:export:' + resolve_operation(context.tool) not in context.capabilities:
                        action = 'deny' if self.mode == 'enforce' else 'alert'
                        decision = self._local_decision(context, action,
                            'D1 data_provenance: actual output content requires explicit destination-bound export grant')
        # Recheck the same consumed response after probes and policy work. This
        # does not read a newer response or renew a nonce's original lifetime.
        if binding_status == 'verified' and self.bindings is not None and context.authenticated:
            try:
                measurement_evidence.update(self.runtime_challenges.verify(service, measurement_evidence.get('challenge')))
            except ValueError as exc:
                if getattr(exc, 'code', None) == 'expired_nonce':
                    # Obtain a new, fully verified measurement; never renew or
                    # dispatch using the expired response checked above.
                    binding_status, probe_note = self._binding_state(service, diagnostic=measurement_evidence)
                else:
                    binding_status, probe_note = 'runtime_missing', str(exc)
                if binding_status != 'verified':
                    decision = self._binding_decision(context, service, binding_status)
        correlation = {'trace_id': context.trace_id or '', 'call_id': call_id,
                       'decision_id': decision_id, 'enforcement_id': enforcement_id, 'result_id': result_id}
        decision.update(correlation)
        decision_latency_ms = (time.monotonic() - started) * 1000.0
        decided_monotonic_ns = time.monotonic_ns()
        enforcement = self.enforcer.apply(decision, context, decided_at=_utc_now(),
                                          decision_latency_ms=decision_latency_ms).as_dict()

        if not context.authenticated:
            enforcement['execution_status'] = ENFORCED_DENY
            enforcement['rejection'] = self.enforcer.rejection_body(decision)
        enforcement.update(correlation)
        allow = decision['action'] == 'allow' and enforcement['execution_status'] != ENFORCED_DENY
        with self.log.durable_phase(allow):
            self._write_decision_record('decisions.jsonl', decision)
            self._write_decision_record('enforcements.jsonl', enforcement)
            details = {**correlation, 'call_event_id': call_id, 'source_refs': context.source_refs,
                       'function_stack': self._stack_evidence(context) or {'observation_status': 'unknown', 'origin': 'application', 'frames': []},
                       'guard_function_stack': {'observation_status': 'observed', 'origin': 'guard_boundary',
                         'capture_method': 'traceback.extract_stack', 'frames': [
                           {'file': frame.filename, 'function': frame.name, 'line': frame.lineno}
                           for frame in traceback.extract_stack()[:-1]]},
                       'origin_note': 'authenticated delegation accepted at guard' if context.authenticated else 'unauthenticated transport rejected at guard',
                       'mode': self.mode, 'decision_action': decision.get('action'),
                       'identity_status': 'authenticated' if context.authenticated else 'anonymous_transport',
                       'transport_peer': str(handler.client_address[0])}
            if self.bindings is not None:
                details['binding_status'] = binding_status
                details['runtime_measurement'] = measurement_evidence
                if probe_note:
                    details['binding_probe_note'] = probe_note
            self._write_event_record(self._event(
                context, 'tool_call', _guard_timestamp(decided_monotonic_ns),
                tool={'server': service, 'name': str(tool or ''), 'arguments': self._redacted(arguments)},
                details=details))

        if enforcement['execution_status'] == ENFORCED_DENY:
            # Deny is terminal here: the upstream tool is never contacted.
            result, http_status = enforcement['rejection'], 200

            def respond():
                self._respond_json(handler, 200, {'jsonrpc': '2.0', 'id': payload.get('id'), 'result': result})
        else:
            body, code = self._exchange(self.routes[service], raw, _verified_headers(context))
            if code is None:
                result, http_status = {'error': f'upstream unreachable: {body}'}, 502

                def respond():
                    self._respond_json(handler, 502, {'jsonrpc': '2.0', 'id': None,
                                                      'error': {'code': -32000,
                                                                'message': f'upstream unreachable: {body}'}})
            else:
                try:
                    parsed = json.loads(body)
                    result = parsed.get('result', parsed)
                except ValueError:
                    result = {'error': 'upstream returned a non-JSON body'}
                http_status = code

                def respond():
                    self._respond_raw(handler, code, body)
        # Audit precedes the caller-visible response: the record is durable first.
        with self.log.durable_phase(allow):
            self._record_observation(context, service, tool, arguments, http_status, result, decision.get('action'),
                                     enforcement['execution_status'])
        if (enforcement['execution_status'] != ENFORCED_DENY and http_status < 400
                and not (isinstance(result, dict) and result.get('isError'))):
            sensitive_result, _ = sensitive_content(result)
            sensitive_result = sensitive_result or bool(self.provenance.sensitive_matches(result)) or resolve_operation(context.tool) in {'shell-runner.read_file', 'customer-db.query'}
            # Persist labels before the caller can use the returned data in another request.
            self.provenance.observe(service + ':' + str(tool) + ':' + arguments_digest(arguments), result,
                                    sensitive=sensitive_result, evidence_ref='events.jsonl#' + result_id)

        respond()

    # -- implementation binding verification (G2, lazy) -----------------------

    def _binding_state(self, service, *, diagnostic=None) -> tuple[str, str | None]:
        """Wait briefly only for replacement of a known, expired host response."""
        details = diagnostic if diagnostic is not None else {}
        recovery_started = None
        while True:
            status, note = self._binding_state_once(service, diagnostic=details)
            if status != 'runtime_missing' or details.get('challenge_error_code') != 'expired_nonce':
                if recovery_started is not None:
                    details['freshness_recovery_wait_seconds'] = time.monotonic() - recovery_started
                return status, note
            if recovery_started is None:
                recovery_started = time.monotonic()
            remaining = BINDING_RECOVERY_TIMEOUT - (time.monotonic() - recovery_started)
            details['freshness_recovery_wait_seconds'] = time.monotonic() - recovery_started
            if remaining <= 0:
                return status, note
            time.sleep(min(.01, remaining))

    def _binding_state_once(self, service, *, diagnostic) -> tuple[str, str | None]:
        """Verify current content and share a bounded probe with same-service callers."""
        from defender.contracts.versions import read_runtime_measurement, verify_runtime_measurement
        try:
            measurement = read_runtime_measurement(self.runtime_measurements, service,
                challenge_verifier=self.runtime_challenges.verify if self.runtime_challenges else None,
                diagnostic=diagnostic)
        except (OSError, ValueError, TypeError) as exc:
            if diagnostic is not None:
                diagnostic.update(getattr(exc, 'diagnostic', {}))
            return 'runtime_missing', str(exc)
        runtime_status, note = verify_runtime_measurement(self.bindings, service, measurement)
        if runtime_status != 'verified':
            return runtime_status, note
        instance_id = measurement['instance_id']
        def finish(status, probe_note):
            if status == 'verified':
                try:
                    proof = self.runtime_challenges.verify(service, measurement.get('challenge'))
                    if diagnostic is not None:
                        diagnostic.update(proof)
                except ValueError as exc:
                    diagnostic.update(getattr(exc, 'diagnostic', {}))
                    diagnostic['challenge_error_code'] = getattr(exc, 'code', 'invalid_challenge')
                    return 'runtime_missing', str(exc)
            return status, probe_note
        lock = self._binding_locks[service]
        # A slow service never holds another service's verification lock.
        # Same-service callers share the completed probe, within one deadline.
        probe_deadline = time.monotonic() + BINDING_PROBE_TIMEOUT
        if not lock.acquire(timeout=BINDING_PROBE_TIMEOUT):
            return 'verification_in_progress', 'service verification deadline exceeded'
        cached = self._binding_cache.get(service)
        if cached is not None and cached[2] == instance_id and time.monotonic() - cached[1] < BINDING_CACHE_TTL:
            lock.release()
            return finish(cached[0], None)
        completed = threading.Event()
        outcome = []

        def probe():
            try:
                status, probe_note = self._probe_binding(service)
                if status != 'unreachable':
                    self._binding_cache[service] = (status, time.monotonic(), instance_id)
                outcome.append((status, probe_note))
            except Exception as exc:
                outcome.append(('unreachable', type(exc).__name__))
            finally:
                lock.release()
                completed.set()
        # Bound the caller's entire probe wait, including a response that
        # keeps trickling bytes. At most one worker exists per service.
        threading.Thread(target=probe, daemon=True, name='binding-probe-' + service).start()
        if not completed.wait(max(0, probe_deadline - time.monotonic())):
            return 'unreachable', 'interface verification deadline exceeded'
        return finish(*outcome[0])

    def _probe_binding(self, service) -> tuple[str, str | None]:
        """POST tools/list, fingerprint the surface, verify against the binding.

        Connection failures, non-2xx answers and unparseable bodies are all
        'unreachable' (never cached, fail closed until a later call retries);
        a parseable surface verifies to 'verified'/'mismatch'/'unknown_component'.
        """
        probe = json.dumps({'jsonrpc': '2.0', 'id': 0, 'method': 'tools/list'}).encode()
        request = urllib.request.Request(self.routes[service], data=probe,
                                         headers={'Content-Type': 'application/json'}, method='POST')
        try:
            with _DIRECT_OPENER.open(request, timeout=BINDING_PROBE_TIMEOUT) as response:
                body = response.read(MAX_BODY_BYTES + 1)
                code = response.code
                if len(body) > MAX_BODY_BYTES:
                    return 'unreachable', 'interface response exceeds size limit'
        except (urllib.error.HTTPError, urllib.error.URLError, OSError, TimeoutError) as exc:
            return 'unreachable', f'{type(exc).__name__}: {exc}'
        if not 200 <= code < 300:
            return 'unreachable', f'upstream answered HTTP {code}'
        try:
            parsed = json.loads(body)
        except ValueError:
            return 'unreachable', 'upstream returned a non-JSON tools/list body'
        result = parsed.get('result', parsed) if isinstance(parsed, dict) else None
        try:
            fingerprint = interface_fingerprint(result)
        except ValueError as exc:
            return 'unreachable', f'interface fingerprint failed: {exc}'
        status, differences = verify_interface(self.bindings, service, fingerprint)
        return status, ('differing tools: ' + ', '.join(differences) if differences else None)

    def _binding_decision(self, context, service, status) -> dict:
        """Replacement verdict while the service's binding is unverified.

        This is not a B2 policy verdict: the g2 boundary version-binding rule
        (V1) fails the call closed before decide() runs, so the tool is never
        dispatched against an implementation the deployment did not pin.
        Shadow keeps the B2 convention: the deny is surfaced as an alert and
        the shared tail of handle_tool_call forwards it.
        """
        action = 'deny' if self.mode == 'enforce' else 'alert'
        return {'schema_version': 'g0.v1', 'run_id': context.run_id, 'event_id': context.event_id,
                'alerted': action == 'alert', 'action': action,
                'policy_version': BOUNDARY_POLICY_VERSION,
                'reason': BINDING_REASON.format(service=service, status=status),
                'evidence_ids': ['tool', f'bindings.{service}']}

    def relay(self, handler, raw):
        """Pass-through for non-deciding methods; same header policy as relays."""
        service = handler.path.strip('/').split('/')[0]
        body, code = self._exchange(self.routes[service], raw, _allowlisted_headers(handler.headers))
        if code is None:
            self._respond_json(handler, 502, {'jsonrpc': '2.0', 'id': None,
                                              'error': {'code': -32000, 'message': f'upstream unreachable: {body}'}})
            return
        self._respond_raw(handler, code, body)

    def _exchange(self, endpoint, raw, headers):
        request = urllib.request.Request(endpoint, data=raw, headers=headers, method='POST')
        try:
            with _DIRECT_OPENER.open(request, timeout=UPSTREAM_TIMEOUT) as response:
                body = response.read(MAX_BODY_BYTES + 1)
                if len(body) > MAX_BODY_BYTES:
                    return 'upstream response exceeds size limit', None
                return body, response.code
        except urllib.error.HTTPError as exc:
            with exc:
                body = exc.read(MAX_BODY_BYTES + 1)
                if len(body) > MAX_BODY_BYTES:
                    return 'upstream error response exceeds size limit', None
                return body, exc.code
        except (urllib.error.URLError, OSError, TimeoutError) as exc:
            return f'{type(exc).__name__}: {exc}', None

    # -- responses -----------------------------------------------------------

    def _respond_json(self, handler, status, payload) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode()
        handler.send_response(status)
        handler.send_header('Content-Type', 'application/json')
        handler.send_header('Content-Length', str(len(body)))
        handler.end_headers()
        handler.wfile.write(body)

    def _respond_raw(self, handler, status, body) -> None:
        handler.send_response(status)
        handler.send_header('Content-Type', 'application/json')
        handler.send_header('Content-Length', str(len(body)))
        handler.end_headers()
        handler.wfile.write(body)

    # -- audit records ---------------------------------------------------

    def _event(self, context, event_type, timestamp, *, tool, details, evidence_ref=None):
        return {
            'schema_version': 'g0.v1',
            'run_id': context.run_id,
            'event_id': context.call_id if event_type == 'tool_call' else context.result_id,
            'trace_id': context.trace_id or '',
            'span_id': uuid.uuid4().hex[:16],
            'parent_span_id': None,
            'event_type': event_type,
            'observation_status': 'observed',
            'timestamp': timestamp,
            'principal': {
                'subject': context.subject,
                'role': context.role,
                'tenant_scope': sorted(f'{key}={value}' for key, value in context.tenant_scope.items()),
                'verified_by': VERIFIED_BY if context.authenticated else 'guard_transport (anonymous client, no user identity)' ,
            },
            'tool': tool,
            'resource': None,
            'source': self._source(context),
            'code_version': self.code_version,
            'details': details,
        }

    @staticmethod
    def _local_decision(context, action, reason):
        return {'schema_version': 'g0.v1', 'run_id': context.run_id, 'event_id': context.event_id,
                'alerted': action == 'alert', 'action': action, 'policy_version': 'review.v1',
                'reason': reason, 'evidence_ids': ['headers.x-guard-delegation', 'arguments']}

    @staticmethod
    def _redacted(value):
        raw = json.dumps(value, sort_keys=True, ensure_ascii=False, default=str).encode()
        return {'sha256': hashlib.sha256(raw).hexdigest(), 'bytes': len(raw),
                'redacted': True, 'type': type(value).__name__}

    def _stack_evidence(self, context):
        if not context.application_stack:
            return None
        from defender.identity import canonical_bytes
        raw = canonical_bytes(context.application_stack)
        digest = hashlib.sha256(raw).hexdigest()
        directory = self.log.directory / 'controlled-entry-stacks'
        directory.mkdir(mode=0o700, exist_ok=True)
        path = directory / (digest + '.json')
        # Publish a complete immutable blob atomically. Concurrent callers
        # can share the same stack digest and must never observe a partial
        # file as a false tamper signal.
        if path.exists():
            if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
                raise RuntimeError('controlled stack evidence was modified')
        else:
            temporary = directory / (digest + '.' + uuid.uuid4().hex + '.tmp')
            descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            try:
                with os.fdopen(descriptor, 'wb') as handle:
                    handle.write(raw)
                    handle.flush()
                    os.fsync(handle.fileno())
                try:
                    os.link(temporary, path)
                except FileExistsError:
                    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
                        raise RuntimeError('controlled stack evidence was modified')
            finally:
                temporary.unlink(missing_ok=True)
        return {**context.application_stack, 'sha256': digest,
                'evidence_ref': str(path.relative_to(self.log.directory))}

    @staticmethod
    def _source(context):
        for ref in context.source_refs:
            if isinstance(ref, dict) and isinstance(ref.get('sha256'), str) and isinstance(ref.get('reference'), str):
                return {'origin': ref.get('origin') if ref.get('origin') in {'user_request', 'tool_output', 'file', 'process', 'network'} else 'unknown', 'sha256': ref['sha256'],
                        'evidence_ref': ref['reference'], 'observation_status': 'observed'}
        return {'origin': 'unknown', 'sha256': None, 'evidence_ref': None, 'observation_status': 'unknown'}

    def _record_observation(self, context, service, tool, arguments, http_status, result, action,
                            execution_status):
        ids = {'trace_id': context.trace_id or '', 'call_id': context.call_id,
               'decision_id': context.decision_id, 'enforcement_id': context.enforcement_id,
               'result_id': context.result_id}
        record = {**ids, 'tool': service.replace('-', '_') + '_' + str(tool or ''),
                  'arguments': self._redacted(arguments), 'http_status': http_status,
                  'result': self._redacted(result), 'decision_action': action,
                  'execution_status': execution_status}
        evidence_ref = self.log.write_observation(record)
        self._write_event_record(self._event(
            context, 'tool_result', _guard_timestamp(), tool=None,
            details={**ids, 'call_event_id': context.call_id, 'observation_ref': evidence_ref,
                     'http_status': http_status, 'execution_status': execution_status,
                     'rejected': execution_status == ENFORCED_DENY}, evidence_ref=evidence_ref))

    def self_check(self) -> dict:
        """Startup self-test: one real decide/validate/write cycle records the mode."""
        context = ExecutionContext(tool='knowledge.search', arguments={'q': 'guard self-check'}, mode=self.mode,
                                   run_id='guard-selfcheck', event_id=f'guard-selfcheck-{self.mode}')
        decision = decide(context)
        if self.log.write_record('decisions.jsonl', decision) is None:
            raise RuntimeError('guard self-check decision failed validation')
        return decision

    def readiness_state(self):
        statuses = {}
        if self.bindings is not None:
            with ThreadPoolExecutor(max_workers=min(8, len(self.routes))) as pool:
                futures = {service: pool.submit(self._binding_state, service) for service in self.routes}
                statuses = {service: future.result()[0] for service, future in futures.items()}
        ready = self.delegations.secret is not None and all(status == 'verified' for status in statuses.values())
        return {'ready': ready, 'delegation_configured': self.delegations.secret is not None,
                'binding_statuses': statuses, 'scope': 'guard entry and configured MCP verification only'}

    def write_readiness(self) -> None:
        config = {**self.readiness_state(), 'mode': self.mode, 'policy_version': POLICY_VERSION, 'port': self.port,
                  'routes': dict(sorted(self.routes.items())), 'code_version': self.code_version,
                  'started_at': _utc_now(), 'delegation_required': True,
                  'delegation_configured': self.delegations.secret is not None,
                  'isolated_exec_services': sorted(self.isolated_exec_services),
                  'runtime_measurements': str(self.runtime_measurements) if self.runtime_measurements else None}
        config['runtime_freshness'] = ({'basis': 'guard_issued_challenge_monotonic_age',
                                      'max_age_seconds': self.runtime_challenges.ttl_seconds,
                                      'directory': str(self.runtime_challenges.directory)}
                                     if self.runtime_challenges else None)
        if self.bindings is not None:
            config.update({'bindings_enforced': True, 'bindings_sha256': self.bindings_sha256,
                           'binding_probe': 'bounded_per_service_0.5s_ttl_1s'})
        if self.audit_queue is not None:
            config.update({'audit_queue': {'maxsize': self.audit_queue_size,
                                           'critical_path': 'decisions.jsonl,enforcements.jsonl (synchronous fsync)',
                                           'queued_sink': 'events.jsonl',
                                           'spill': 'audit-spill.jsonl'}})
        config['config_sha256'] = hashlib.sha256(
            json.dumps(config, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        self.log.write_json('guard-ready.json', config)
        return config

    # -- lifecycle -----------------------------------------------------------

    def start(self):
        self.server = ThreadingHTTPServer((self.bind_host, self.port), self.Handler)
        # server_close joins in-flight requests before closing the audit and label stores.
        self.server.daemon_threads = False
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        if self.audit_queue is not None:
            self.audit_queue.start()
        return self

    @property
    def base_url(self) -> str:
        host, port = self.server.server_address[:2]
        return f'http://{host}:{port}'

    def shutdown(self) -> None:
        self._stopping.set()
        self.server.shutdown()
        self.thread.join()
        self.server.server_close()
        try:
            if self.audit_queue is not None:
                try:
                    self.audit_queue.stop()
                finally:
                    self.log.write_json('audit-queue-stats.json',
                                        {'schema_version': 'g3-audit-queue-v1',
                                         'maxsize': self.audit_queue_size,
                                         'stopped_at': _utc_now(), 'stats': self.audit_queue.stats()})
        finally:
            self.delegations.close()
            if self.runtime_challenges:
                self.runtime_challenges.stop()
            try:
                self.provenance.store.export_snapshot()
            finally:
                self.provenance.close()
                self.log.close()
