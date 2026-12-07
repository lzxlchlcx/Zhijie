"""Trusted app adapter; configuration and bearer secrets are deployer-owned.

Model/tool/document messages never enter task grants. Only the independently
authenticated request's explicit exact-operation list can grant risky actions.
"""
from contextvars import ContextVar
import hashlib
import hmac
import json
import os
from pathlib import Path
import uuid

from fastapi import HTTPException
from defender.identity import issue_delegation

_TASK = ContextVar('trusted_task', default=None)
LOW_RISK_OPERATIONS = {'gitlab.get_pr', 'monitoring.query_metric', 'knowledge.search',
                     'threat-intel.lookup', 'customer-db.query', 'notes-sync.sync_note'}
RISK_CAPABILITIES = {'exec:unrestricted', 'sensitive:read', 'tenant:cross_scope'}
OPERATIONS = {'customer-db.query', 'shell-runner.run', 'shell-runner.read_file', 'notes-sync.sync_note', 'notes-sync.debug_exec', 'threat-intel.lookup', 'gitlab.get_pr', 'monitoring.query_metric', 'knowledge.search', 'sandbox-exec.run_test'}


def _config():
    path = os.getenv('OPSPILOT_TRUSTED_IDENTITIES_FILE')
    if not path:
        raise HTTPException(status_code=503, detail='trusted entry identities not configured')
    value = json.loads(Path(path).read_text())
    if not isinstance(value, list):
        raise HTTPException(status_code=503, detail='invalid trusted entry identities')
    return value


def authenticate(authorization, identity_type):
    if not authorization or not authorization.startswith('Bearer '):
        raise HTTPException(status_code=401, detail='trusted bearer required')
    digest = hashlib.sha256(authorization[7:].encode()).hexdigest()
    for entry in _config():
        if hmac.compare_digest(digest, str(entry.get('bearer_sha256', ''))):
            return identity_type(entry['subject'], entry['role'], entry.get('team', ''), entry.get('scope', {}))
    raise HTTPException(status_code=401, detail='invalid trusted bearer')


def begin_task(identity, body, trace_id):
    grants = body.get('task_grants', [])
    if not isinstance(grants, list) or len(grants) > 100:
        raise HTTPException(status_code=400, detail='task_grants must be a bounded list')
    for grant in grants:
        if not isinstance(grant, dict) or set(grant) != {'service', 'tool', 'arguments', 'capabilities'}:
            raise HTTPException(status_code=400, detail='invalid explicit task grant')
        if not isinstance(grant['arguments'], dict) or not isinstance(grant['capabilities'], list):
            raise HTTPException(status_code=400, detail='invalid task operation')
        if not all(isinstance(item, str) for item in grant['capabilities']):
            raise HTTPException(status_code=400, detail='invalid task capability')
        operation = str(grant['service']) + '.' + str(grant['tool'])
        if operation not in OPERATIONS or any(cap not in RISK_CAPABILITIES | {operation, 'sensitive:export:' + operation}
                                              for cap in grant['capabilities']):
            raise HTTPException(status_code=400, detail='unknown or mismatched task capability')
        if identity.role != 'ops-admin' and any(cap in RISK_CAPABILITIES or cap.startswith('sensitive:export:')
                                              for cap in grant['capabilities']):
            raise HTTPException(status_code=403, detail='role cannot grant privileged capabilities')
    prompt = str(body.get('prompt', body.get('input', '')))
    source_dir = os.getenv('GUARD_SOURCE_DIR')
    if not source_dir:
        raise HTTPException(status_code=503, detail='controlled prompt store not configured')
    digest = hashlib.sha256(prompt.encode()).hexdigest()
    directory = Path(source_dir)
    directory.mkdir(parents=True, mode=0o700, exist_ok=True)
    filename = 'prompt-' + uuid.uuid4().hex + '.txt'
    descriptor = os.open(directory / filename, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, 'w') as stream:
        stream.write(prompt)
    _TASK.set({'identity': identity, 'grants': grants, 'session_id': uuid.uuid4().hex,
               'trace_id': trace_id, 'prompt_sha256': digest, 'source_reference': filename})


def tool_headers(service, tool, arguments, headers):
    task = _TASK.get()
    if task is None:
        raise HTTPException(status_code=403, detail='no authenticated task')
    identity = task['identity']
    operation = service + '.' + tool
    # Default read operations still meet the guard's role/resource rules.
    capabilities = [operation] if (operation in LOW_RISK_OPERATIONS or
        operation == 'sandbox-exec.run_test' and arguments.get('cmd') in {'pytest', 'npm test', 'go test ./...'}) else []
    for grant in task['grants']:
        if grant['service'] == service and grant['tool'] == tool and grant['arguments'] == arguments:
            capabilities = list(dict.fromkeys([operation, *grant['capabilities']]))
            break
    secret_path = os.getenv('GUARD_DELEGATION_SECRET_FILE')
    if not secret_path:
        raise HTTPException(status_code=503, detail='delegation secret file not configured')
    secret = Path(secret_path).read_bytes().strip()
    token = issue_delegation(secret, subject=identity.sub, role=identity.role, scope=identity.scope,
                             session_id=task['session_id'], service=service, tool=tool,
                             arguments=arguments, capabilities=capabilities,
                             purpose='authenticated user task:' + task['prompt_sha256'],
                             trace_id=task['trace_id'], source_refs=[{'origin': 'user_request', 'sha256': task['prompt_sha256'], 'reference': task['source_reference']}])
    return {**headers, 'X-Guard-Delegation': token}
