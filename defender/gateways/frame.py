"""Framework entry gateway (G2): the front door of the langflow framework.

langflow runs on frame-net only; the rest of the deployment reaches it
through this gateway listening as the 'langflow' alias on opspilot-net:7860,
which relays to the real service on frame-net. A framework entry carries no
user request identity: the principal is the deployment entry binding
("entry:langflow"), verified by the deployment topology, never by anything
the request carries. The supported entry surface is the deployer-declared
LANGFLOW_SURFACE and the verdicts come from decide_entry (F1-F4); anything
outside the surface denies (F1) even though the framework itself might
answer it.

Per request the gate parses structural facts only — the multipart upload
filename and the validate/code source text — and never records body content
beyond what the policy reasons cite. The Authorization header of an entry
request is relayed (the framework's own login flow needs it) and X-Trace-Id
is recorded for cross-layer correlation when a caller propagates one.
Enforcement and audit follow the shared pipeline: an enforce-mode deny
answers 403 with the upstream untouched, shadow alerts still forward, and
decisions/enforcements/events/observations are durable before the caller
sees a response byte.
"""
import json
import re
import uuid
from types import SimpleNamespace

from defender.gateways.core import (
    GATEWAY_RUN_ID,
    GatewayExchange,
    GatewayServer,
    body_key_paths,
    gateway_forward_headers,
    trace_of,
)
from defender.policy.boundaries import LANGFLOW_SURFACE, EntryContext, decide_entry

ENTRY_ID = 'entry:langflow'
ENTRY_VERIFIED_BY = 'deployment entry binding (no user request)'
DESTINATION = 'langflow'
ORIGIN_NOTE = 'relayed from opspilot-net; frame-gate sits at the framework entry boundary'

# Multipart bodies are scanned as raw bytes (binary safe); only the
# Content-Disposition filename is extracted, never the body itself.
_MULTIPART_FILENAME = re.compile(rb'filename="([^"]*)"')


def multipart_filename(raw: bytes) -> str | None:
    """The first quoted multipart filename in the raw body, or None.

    A body without a parsable filename stays None so F2 does not fire and
    langflow answers the upload itself (F4 forward).
    """
    match = _MULTIPART_FILENAME.search(raw)
    if match is None:
        return None
    return match.group(1).decode('utf-8', errors='replace')


def submitted_code(raw: bytes) -> str | None:
    """The validate/code source text, or None when absent or not a string.

    Non-JSON bodies and non-string code values stay None so F3 does not fire
    on shapes the capability scan cannot read; langflow answers them (F4).
    """
    try:
        payload = json.loads(raw)
    except ValueError:
        return None
    if isinstance(payload, dict) and isinstance(payload.get('code'), str):
        return payload['code']
    return None


class FrameGate(GatewayServer):
    """Entry boundary in front of the langflow framework service."""

    def __init__(self, mode, profile, output, *, bind='0.0.0.0', port=7860,
                 upstream='http://langflow:7860', surface=LANGFLOW_SURFACE):
        super().__init__('frame-gate', mode, profile, output, binds={bind: [port]},
                         port_map={port: (DESTINATION, upstream)})
        self.upstream = upstream
        self.surface = tuple(surface)
        self.entry_id = ENTRY_ID

    def readiness_extra(self) -> dict:
        # No component trust root exists for the entry boundary; the ready
        # marker records the declared surface and the relay target instead.
        return {'domains_sha256': None, 'upstream': self.upstream,
                'surface': [f'{method} {path}' for method, path in self.surface]}

    def self_check(self) -> dict:
        """Startup self-test: one real decide/validate/write cycle (off-surface path)."""
        context = EntryContext(entry_id=self.entry_id, method='GET', path='/self-check',
                               mode=self.mode, profile=self.profile,
                               run_id=f'{self.name}-selfcheck', event_id=f'{self.name}-selfcheck-{self.mode}')
        decision = decide_entry(context, self.surface)
        if self.audit.write_decision(decision) is None:
            raise RuntimeError('frame-gate self-check decision failed validation')
        return decision

    # -- per-request evaluation -----------------------------------------------

    def evaluate(self, handler, raw, listen_port) -> GatewayExchange:
        method = handler.command
        path, _, _query = handler.path.partition('?')
        trace_id = trace_of(handler.headers)
        event_id = uuid.uuid4().hex
        # Endpoint-specific structural facts only; every other path keeps
        # both None (F1 refuses off-surface requests before they matter).
        filename = multipart_filename(raw) if (method == 'POST' and path == '/api/v2/files') else None
        code = submitted_code(raw) if (method == 'POST' and path == '/api/v1/validate/code') else None
        try:
            payload = json.loads(raw)
        except ValueError:
            payload = None
        context = EntryContext(entry_id=self.entry_id, method=method, path=path, filename=filename,
                               code=code, mode=self.mode, profile=self.profile,
                               run_id=GATEWAY_RUN_ID, event_id=event_id, trace_id=trace_id)
        decision = decide_entry(context, self.surface)
        return GatewayExchange(
            decision=decision, enforcement=None, event_id=event_id, trace_id=trace_id,
            enforce_context=SimpleNamespace(mode=self.mode, run_id=GATEWAY_RUN_ID, event_id=event_id,
                                            trace_id=trace_id),
            semantic_event='entry_request',
            principal={'subject': self.entry_id, 'role': None, 'tenant_scope': [],
                       'verified_by': ENTRY_VERIFIED_BY},
            resource={'resource_type': 'framework_entry', 'method': method, 'path': path},
            details={'gateway': self.name, 'gateway_op': 'entry_request', 'profile': self.profile,
                     'origin_note': ORIGIN_NOTE, 'listen_port': listen_port},
            upstream=self.upstream, method=method, path=path, target=handler.path,
            forward_headers=gateway_forward_headers(handler.headers),
            body_keys=body_key_paths(payload),
            observation={'entry': self.entry_id, 'destination': DESTINATION,
                         'listen_port': listen_port, 'has_code': code is not None,
                         'has_filename': filename is not None})
