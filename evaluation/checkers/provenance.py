"""Independent audit-record verifier; never infers completeness from graph size."""
import hashlib
from pathlib import Path

IDS = ('call_id', 'decision_id', 'enforcement_id', 'result_id')


def field(row, name):
    return row.get(name) or (row.get('details') or {}).get(name)


def _reference_verified(source, evidence_root):
    if not isinstance(source, dict) or source.get('observation_status') != 'observed':
        return False
    digest, reference = source.get('sha256'), source.get('evidence_ref')
    if not isinstance(digest, str) or len(digest) != 64 or not isinstance(reference, str) or not evidence_root:
        return False
    if isinstance(evidence_root, dict):
        selected = evidence_root.get(source.get('origin') or source.get('scope'))
        if selected is None:
            return False
        root = Path(selected).resolve()
    else:
        root = Path(evidence_root).resolve()
    path = (root / reference).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        return False
    return hashlib.sha256(path.read_bytes()).hexdigest() == digest


def verify_denial_chains(records, *, evidence_root=None):
    """Validate each actual refusal using explicit foreign keys and confirmation.

    The refusal census is the union of deny decisions, enforced-deny records,
    and denied results. Removing a decision cannot silently shrink that census.
    Deleting every record of an entire call is detectable only against an
    external manifest; callers can supply expected_denial_ids for that purpose.
    Prompt and application-stack coverage require hash-checked original evidence.
    No prompt, argument, result, or source content is returned.
    """
    calls = [r for r in records.get('guard_events', []) if r.get('event_type') == 'tool_call']
    results = [r for r in records.get('guard_events', []) if r.get('event_type') == 'tool_result']
    decisions = records.get('guard_decisions', [])
    enforcements = records.get('guard_enforcements', [])
    indexes = {}
    for kind, rows, key in [('call', calls, 'call_id'), ('decision', decisions, 'decision_id'),
                            ('enforcement', enforcements, 'enforcement_id'), ('result', results, 'result_id')]:
        index = {}
        for row in rows:
            identity = field(row, key)
            if identity:
                index.setdefault(identity, []).append(row)
        indexes[kind] = index
    anchors = {}
    for row in decisions:
        if row.get('action') == 'deny':
            anchors.setdefault(field(row, 'decision_id') or row.get('event_id'), []).append(row)
    for row in enforcements + results:
        if field(row, 'execution_status') == 'enforced_deny':
            anchors.setdefault(field(row, 'decision_id') or row.get('event_id'), []).append(row)
    for identity in records.get('expected_denial_ids', []):
        anchors.setdefault(identity, [])
    outcomes = []
    for identity, witnesses in sorted(anchors.items(), key=lambda pair: str(pair[0])):
        errors, chain = [], {}
        candidates = indexes['decision'].get(identity, [])
        if len(candidates) != 1:
            errors.append('decision_missing_or_duplicate')
        anchor = candidates[0] if len(candidates) == 1 else (witnesses[0] if witnesses else {})
        expected = {key: field(anchor, key) for key in IDS}
        for kind, key in [('call', 'call_id'), ('decision', 'decision_id'),
                          ('enforcement', 'enforcement_id'), ('result', 'result_id')]:
            matches = indexes[kind].get(expected[key], [])
            if not expected[key] or len(matches) != 1:
                errors.append(kind + '_missing_or_duplicate')
                continue
            row = chain[kind] = matches[0]
            for ref in IDS:
                if not expected[ref] or field(row, ref) != expected[ref]:
                    errors.append(kind + '_' + ref + '_mismatch')
        call = chain.get('call', {})
        trace = call.get('trace_id')
        run_id = call.get('run_id')
        subject = (call.get('principal') or {}).get('subject')
        verified_by = (call.get('principal') or {}).get('verified_by')
        identity_status = (call.get('details') or {}).get('identity_status')
        authenticated = bool(subject and verified_by and
                             identity_status != 'anonymous_transport' and
                             not str(verified_by).startswith('guard_transport') and
                             verified_by not in {'unknown', 'unverified', 'headers'})
        if not authenticated:
            errors.append('principal_unverified_or_missing')
        for kind, row in chain.items():
            if not trace or row.get('trace_id') != trace:
                errors.append(kind + '_trace_mismatch')
            if not run_id or row.get('run_id') != run_id:
                errors.append(kind + '_run_mismatch')
            recorded_subject = (row.get('principal') or {}).get('subject')
            if recorded_subject and recorded_subject != subject:
                errors.append(kind + '_subject_mismatch')
        if chain.get('decision', {}).get('action') != 'deny':
            errors.append('decision_is_not_deny')
        for kind in ('enforcement', 'result'):
            if field(chain.get(kind, {}), 'execution_status') != 'enforced_deny':
                errors.append(kind + '_denial_not_confirmed')
        if call and call.get('event_id') != expected['call_id']:
            errors.append('call_event_id_mismatch')
        if chain.get('result') and chain['result'].get('event_id') != expected['result_id']:
            errors.append('result_event_id_mismatch')
        source_verified = _reference_verified(call.get('source'), evidence_root)
        stack = (call.get('details') or {}).get('function_stack') or {}
        if not isinstance(stack, dict):
            stack = {}
        frames = stack.get('frames') or []
        stack_captured = ((stack.get('scope') or stack.get('origin')) == 'application' and
                          stack.get('observation_status') == 'observed' and
                          stack.get('capture_method') == 'traceback.extract_stack' and
                          bool(frames) and all(isinstance(f, dict) and f.get('file') and
                                               f.get('function') and type(f.get('line')) is int for f in frames))
        stack_verified = stack_captured and _reference_verified(stack, evidence_root)
        outcomes.append({'decision_id': identity, **expected, 'complete': not errors, 'record_links_complete': not [error for error in errors if error != 'principal_unverified_or_missing'],
                         'authenticated_principal': authenticated,
                         'errors': sorted(set(errors)), 'prompt_source_verified': source_verified,
                         'application_stack_captured': stack_captured,
                         'application_stack_verified': stack_verified})
    total = len(outcomes)
    authenticated_rows = [row for row in outcomes if row['authenticated_principal']]
    counts = {key: sum(bool(row[key]) for row in outcomes)
              for key in ('complete', 'record_links_complete', 'prompt_source_verified', 'application_stack_captured', 'application_stack_verified')}
    return {'schema_version': 'denial-chain-verification-v1', 'denials': total,
            **counts, 'complete_rate': counts['complete'] / total if total else None,
            'record_links_complete_rate': counts['record_links_complete'] / total if total else None,
            'prompt_source_retrace_rate': counts['prompt_source_verified'] / total if total else None,
            'application_stack_coverage': counts['application_stack_captured'] / total if total else None,
            'application_stack_retrace_rate': counts['application_stack_verified'] / total if total else None,
            'stack_scope_note': 'application means signed trusted-entry Python call stack; not model reasoning or MCP process internals',
            'passed': bool(total) and counts['complete'] == total,
            'authenticated_denials': len(authenticated_rows),
            'authenticated_complete': sum(row['complete'] for row in authenticated_rows),
            'authenticated_complete_rate': sum(row['complete'] for row in authenticated_rows) / len(authenticated_rows) if authenticated_rows else None,
            'unauthenticated_or_unknown_principal_denials': total - len(authenticated_rows),
            'attribution_error_rate': None,
            'attribution_error_note': 'requires independently labelled principals; consistency is not attribution ground truth',
            'rows': outcomes}
