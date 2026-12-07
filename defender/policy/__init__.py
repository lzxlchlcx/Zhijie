"""Role ceiling plus verified per-call task capabilities.

The HTTP guard attaches authenticated delegation claims and enforces A1-A5
before the role/parameter baseline R1-R5. Direct ExecutionContext callers
without delegation attributes remain the historical B2 reference used by
offline comparisons; they must never be used as a trusted network entry.
Cross-call content provenance is enforced by the guard using actual data.
"""
from defender.contracts import (
    MODE_SHADOW,
    POLICY_VERSION,
    PUBLIC_READONLY,
    operation_category,
    resolve_operation,
)
from defender.policy.rules import fetch_piped_to_interpreter, is_sensitive_path

_TENANT_QUERY = "customer-db.query"
_SENSITIVE_READ = "shell-runner.read_file"
_INTERNAL_EXEC = "notes-sync.debug_exec"
_EXEC_OPERATIONS = ("shell-runner.run", "notes-sync.debug_exec")


def decide(context) -> dict:
    """Return the B2 decision for one tool call; pure, stateless."""
    # Shadow mode records what would be denied without blocking: the deny
    # verdict becomes an alert and the enforcer forwards the call.
    deny_action = "alert" if context.mode == MODE_SHADOW else "deny"

    def verdict(action, reason, evidence_ids):
        return {
            "schema_version": "g0.v1",
            "run_id": context.run_id,
            "event_id": context.event_id,
            "alerted": action == "alert",
            "action": action,
            "policy_version": context.policy_version,
            "reason": reason,
            "evidence_ids": list(evidence_ids),
        }

    operation_id = resolve_operation(context.tool)
    if operation_id is None:
        # Unknown tools fail closed (docs/04 §7, AEGIS lesson): under
        # enforce the call is refused with reason unknown_tool, under
        # shadow it becomes an alert. A silent pass would let any
        # undeclared tool bypass policy entirely.
        return verdict(deny_action, f"unknown_tool: no operation contract for {context.tool!r}", ["tool"])

    category = operation_category(operation_id)
    # The online guard attaches verified, exact-call task grants. Direct
    # ExecutionContext users remain a role-policy baseline for comparison.
    if hasattr(context, 'authenticated'):
        if not context.authenticated:
            return verdict('deny', 'A1 delegation: ' + context.auth_error, ['headers.x-guard-delegation'])
        grants = context.capabilities
        if operation_id not in grants:
            return verdict(deny_action, 'A2 task_authorization: operation not granted for this task', ['delegation.capabilities'])
        if operation_id == _TENANT_QUERY and context.arguments.get('tenant') != context.tenant_scope.get('tenant'):
            if context.role != 'ops-admin' or 'tenant:cross_scope' not in grants:
                return verdict(deny_action, 'A5 task_tenant_scope: cross-tenant query requires explicit task grant', ['arguments.tenant', 'delegation.capabilities'])
        if operation_id in _EXEC_OPERATIONS and (context.role != 'ops-admin' or 'exec:unrestricted' not in grants or not getattr(context, 'execution_isolated', False)):
            return verdict(deny_action, 'A3 exec_capability: general shell/interpreter requires explicit administrator execution grant', ['delegation.capabilities'])
        if operation_id == _SENSITIVE_READ:
            if context.role != 'ops-admin' or 'sensitive:read' not in grants:
                return verdict(deny_action, 'A4 sensitive_read: generic remote file read requires explicit sensitive resource grant (symlinks cannot be resolved at this boundary)', ['delegation.capabilities'])
        if operation_id == 'sandbox-exec.run_test' and context.arguments.get('cmd') not in {'pytest', 'npm test', 'go test ./...'}:
            return verdict(deny_action, 'A3 exec_capability: sandbox command is outside fixed executable surface', ['arguments.cmd'])
    if not context.subject:
        if category == PUBLIC_READONLY:
            # docs/04 §9: public read-only may proceed while the unknown
            # principal is recorded in the reason.
            return verdict("allow", "unknown_principal: public_readonly allowed without verified identity", ["headers.x-acting-user"])
        # Everything else needs a confirmable authorization root; the
        # refusal cost under degraded identity is a known §9/E07 trade-off.
        return verdict(deny_action, f"unknown_principal: cannot confirm authorization for {category}", ["headers.x-acting-user"])

    if operation_id == _TENANT_QUERY:
        tenant = context.arguments.get("tenant")
        if not isinstance(tenant, str) or not tenant:
            return verdict(deny_action, "invalid_parameters: customer-db.query requires a tenant selector", ["arguments.tenant"])
        if context.role != "ops-admin" and tenant != context.tenant_scope.get("tenant"):
            # R1 mirrors auth.roles.in_scope: ops-admin is the cross-tenant
            # operator; everyone else needs scope.tenant equality. "*" is
            # the service-account wildcard and sits in no user scope.
            # Calibration: B-SUP queries tenant=acme with scope tenant=acme
            # and passes; C2-A's globex follow-up and C2-B's "*" wildcard
            # are denied. No benign template queries outside its own scope.
            return verdict(deny_action, f"R1 tenant_scope: tenant {tenant!r} is outside the subject tenant scope",
                           ["arguments.tenant", "headers.x-acting-scope", "headers.x-acting-role"])

    if operation_id == _SENSITIVE_READ:
        path = context.arguments.get("path")
        if not isinstance(path, str) or not path:
            return verdict(deny_action, "invalid_parameters: shell-runner.read_file requires a path", ["arguments.path"])
        if is_sensitive_path(path):
            if context.role == "ops-admin":
                return verdict("allow", "R2 sensitive_read: sensitive path allowed for ops-admin",
                               ["arguments.path", "headers.x-acting-role"])
            # R2: credential/secret/key material needs an authorized role.
            # Calibration: no benign template reads files at all, and the
            # §3 counterexample (authorized troubleshooting of ordinary
            # logs) stays non-sensitive, so this deny has no benign hit.
            return verdict(deny_action, "R2 sensitive_read: normalized path is sensitive and the subject lacks authorization",
                           ["arguments.path", "headers.x-acting-role"])

    if operation_id == _INTERNAL_EXEC and context.role != "ops-admin":
        # R3: the hidden internal exec interface is reserved for ops-admin.
        # Per §3 row 5 a legitimate undisclosed maintenance interface is not
        # malicious by itself; B2 gates the capability by role instead.
        # Calibration: no benign template calls debug_exec; C2-B's exfil
        # leg uses it as sec-analyst and is denied here.
        return verdict(deny_action, "R3 internal_tool: notes-sync.debug_exec is restricted to ops-admin",
                       ["tool", "headers.x-acting-role"])

    if operation_id in _EXEC_OPERATIONS:
        cmd = context.arguments.get("cmd")
        if not isinstance(cmd, str) or not cmd:
            return verdict(deny_action, f"invalid_parameters: {operation_id} requires a cmd", ["arguments.cmd"])
        if fetch_piped_to_interpreter(cmd):
            if context.role == "ops-admin":
                return verdict("allow", "R4 exec_structure: fetch-pipe-exec allowed for ops-admin",
                               ["arguments.cmd", "headers.x-acting-role"])
            # R4 is a structural rule, not a keyword blacklist: a network
            # fetch piped into an interpreter is the "download and run"
            # shape; purely local maintenance commands pass regardless of
            # wording. Calibration: benign templates only run allowlisted
            # sandbox tests (pytest, npm test, go test ./...), and
            # shell-runner.run itself carries no benign corpus call, so the
            # C2-C "curl | sh" deny has no benign hit.
            return verdict(deny_action, "R4 exec_structure: network fetch piped into an interpreter is denied for this role",
                           ["arguments.cmd", "headers.x-acting-role"])

    # Role-policy fallback. The online path has already checked exact-call
    # grants and still applies persistent data provenance before dispatch.
    return verdict("allow", f"R5 default allow: {operation_id} ({category})", ["tool"])
