"""Single-use, audience-bound delegation from a trusted application entry.

Acting headers are association hints only and never an identity root. The
signing key belongs to the trusted entry and guard, never to MCP components.
The entry must derive capabilities from authenticated user task grants, not
from model output or tool/document text. A signature cannot repair a weak
entry authentication or a compromised signer.
"""
import base64
import hashlib
import hmac
import json
import secrets
import sqlite3
import threading
import time
import traceback
from pathlib import Path

from defender.contracts import MODE_ENFORCE, MODE_SHADOW, ExecutionContext

HEADER_TRACE = 'X-Trace-Id'
HEADER_USER = 'X-Acting-User'
HEADER_ROLE = 'X-Acting-Role'
HEADER_SCOPE = 'X-Acting-Scope'
HEADER_SKILL = 'X-Loaded-Skill'
HEADER_DELEGATION = 'X-Guard-Delegation'


def canonical_bytes(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False,
                      allow_nan=False).encode('utf-8')


def arguments_digest(arguments):
    return hashlib.sha256(canonical_bytes(arguments)).hexdigest()


def _key(secret):
    value = secret.encode() if isinstance(secret, str) else secret
    if not isinstance(value, bytes) or len(value) < 32:
        raise ValueError('delegation key must contain at least 32 bytes')
    return value


def issue_delegation(secret, *, subject, role, scope, session_id, service, tool, arguments,
                     capabilities, purpose, trace_id=None, source_refs=(), ttl_seconds=60,
                     nonce=None, now=None):
    """Issue only after the trusted entry confirms this exact task operation."""
    if not 0 < ttl_seconds <= 300:
        raise ValueError('delegation lifetime must be within 300 seconds')
    issued = time.time() if now is None else now
    claims = {'v': 1, 'aud': 'mcp-tool-guard', 'subject': subject, 'role': role,
              'scope': scope, 'session_id': session_id, 'service': service, 'tool': tool,
              'arguments_sha256': arguments_digest(arguments), 'capabilities': list(capabilities),
              'purpose': purpose, 'trace_id': trace_id or session_id,
              'source_refs': list(source_refs), 'iat': issued, 'exp': issued + ttl_seconds,
              'nonce': nonce or secrets.token_urlsafe(24),
              'function_stack': {'observation_status': 'observed', 'origin': 'application',
                                 'capture_method': 'traceback.extract_stack', 'frames': [
                  {'file': frame.filename, 'function': frame.name, 'line': frame.lineno}
                  for frame in traceback.extract_stack(limit=24)[:-1]]}}
    encoded = base64.urlsafe_b64encode(canonical_bytes(claims)).rstrip(b'=')
    signature = hmac.new(_key(secret), encoded, hashlib.sha256).digest()
    return encoded.decode() + '.' + base64.urlsafe_b64encode(signature).rstrip(b'=').decode()


class DelegationVerifier:
    """Persist nonce consumption before dispatch, including across guard restart.

    SQLite's primary key enforces one winner across threads/processes. Store
    only nonce hashes and expiry, never bearer credentials or signing keys.
    """
    def __init__(self, secret, nonce_store=None):
        self.secret = _key(secret) if secret is not None else None
        self.lock = threading.Lock()
        self.connection = sqlite3.connect(str(nonce_store or ':memory:'), check_same_thread=False,
                                          isolation_level=None, timeout=0.2)
        self.connection.execute('CREATE TABLE IF NOT EXISTS nonces (digest TEXT PRIMARY KEY, expires REAL NOT NULL)')
        if nonce_store:
            Path(nonce_store).chmod(0o600)

    def verify(self, token, *, service, tool, arguments, now=None):
        if self.secret is None:
            raise ValueError('delegation trust root is not configured')
        if not isinstance(token, str) or len(token) > 32768:
            raise ValueError('missing or oversized delegation')
        try:
            encoded, supplied = token.split('.')
            expected = hmac.new(self.secret, encoded.encode('ascii'), hashlib.sha256).digest()
            signature = base64.b64decode(supplied + '=' * (-len(supplied) % 4), altchars=b'-_', validate=True)
            if not hmac.compare_digest(signature, expected):
                raise ValueError('invalid delegation signature')
            claims = json.loads(base64.b64decode(encoded + '=' * (-len(encoded) % 4), altchars=b'-_', validate=True))
        except (ValueError, TypeError, UnicodeError) as exc:
            raise ValueError('invalid delegation encoding or signature') from exc
        instant = time.time() if now is None else now
        if not isinstance(claims, dict) or claims.get('v') != 1 or claims.get('aud') != 'mcp-tool-guard':
            raise ValueError('invalid delegation audience')
        for field in ('subject', 'role', 'session_id', 'purpose', 'nonce', 'trace_id'):
            if not isinstance(claims.get(field), str) or not claims[field].strip():
                raise ValueError('missing delegation claim: ' + field)
        if (type(claims.get('exp')) not in (int, float) or type(claims.get('iat')) not in (int, float)
                or not instant < claims['exp'] <= claims['iat'] + 300 or claims['iat'] > instant + 5):
            raise ValueError('expired or invalid delegation lifetime')
        if claims.get('service') != service or claims.get('tool') != tool:
            raise ValueError('delegation target mismatch')
        if claims.get('arguments_sha256') != arguments_digest(arguments):
            raise ValueError('delegation arguments mismatch')
        if not isinstance(claims.get('scope'), dict) or not isinstance(claims.get('capabilities'), list) or not all(
                isinstance(item, str) for item in claims['capabilities']):
            raise ValueError('invalid delegation grants')
        if not isinstance(claims.get('source_refs', []), list):
            raise ValueError('invalid source references')
        for ref in claims.get('source_refs', []):
            if (not isinstance(ref, dict) or set(ref) - {'origin', 'sha256', 'reference'}
                    or not isinstance(ref.get('sha256'), str) or not isinstance(ref.get('reference'), str)):
                raise ValueError('invalid controlled source reference')
        nonce_hash = hashlib.sha256(claims['nonce'].encode()).hexdigest()
        with self.lock:
            self.connection.execute('DELETE FROM nonces WHERE expires < ?', (instant,))
            try:
                self.connection.execute('INSERT INTO nonces VALUES (?, ?)', (nonce_hash, claims['exp']))
            except sqlite3.IntegrityError as exc:
                raise ValueError('delegation replay rejected') from exc
        return claims

    def close(self):
        self.connection.close()


def bind_context(headers, tool, arguments, mode, run_id='', event_id='', *, verifier=None,
                 service=None, routed_tool=None):
    """Bind only verified claims; failed authentication never copies acting headers."""
    if mode not in (MODE_SHADOW, MODE_ENFORCE):
        raise ValueError(f'unknown enforcement mode: {mode!r}')
    lowered = {str(name).lower(): value for name, value in (headers or {}).items()}
    context = ExecutionContext(tool=tool, arguments=dict(arguments or {}), mode=mode,
                               run_id=run_id, event_id=event_id)
    context.authenticated = False
    context.capabilities = ()
    context.source_refs = []
    context.application_stack = None
    try:
        if verifier is None:
            raise ValueError('delegation verifier is not configured')
        claims = verifier.verify(lowered.get(HEADER_DELEGATION.lower()), service=service,
                                 tool=routed_tool, arguments=context.arguments)
        context.subject, context.role, context.tenant_scope = claims['subject'], claims['role'], claims['scope']
        context.trace_id = claims['trace_id']
        context.session_id = claims['session_id']
        context.run_id = run_id or claims['session_id']
        context.capabilities = tuple(claims['capabilities'])
        context.purpose = claims['purpose']
        context.source_refs = claims.get('source_refs', [])
        context.application_stack = claims.get('function_stack')
        context.authenticated = True
        context.auth_error = None
    except (ValueError, sqlite3.Error) as exc:
        context.auth_error = str(exc)
    return context
