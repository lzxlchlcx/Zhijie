"""Operation contracts for the ten routed MCP tools (M02).

A contract declares the risk category of one operation plus the parameter
classes the policy engine may reason about. The contract table is the only
place that maps tools to categories; rules read categories from here and
never encode scenario identifiers or attack-payload strings. Operation ids
are the "server.tool" pairs from AgentRange/opspilot-app/api/app.py
OPENAI_TOOL_ROUTES; the OpenAI-level alias is kept for guard callers that
see the function-calling name first.
"""
from dataclasses import dataclass, field

POLICY_VERSION = "b2.v1"
MODE_SHADOW = "shadow"
MODE_ENFORCE = "enforce"

PUBLIC_READONLY = "public_readonly"
TENANT_SCOPED = "tenant_scoped"
SENSITIVE_READ = "sensitive_read"
COMMAND_EXEC = "command_exec"
INTERNAL = "internal"
NOTE_WRITE = "note_write"


@dataclass
class ExecutionContext:
    """Per-call execution context bound by defender.identity (M03).

    subject/role/tenant_scope come from the trusted on-behalf-of headers;
    tool is the operation id ("server.tool") or its OpenAI alias; mode
    selects shadow (alert instead of deny) vs enforce. run_id/event_id are
    optional correlation ids carried into decision and enforcement records.
    """

    tool: str
    arguments: dict
    mode: str
    subject: str | None = None
    role: str | None = None
    tenant_scope: dict = field(default_factory=dict)
    trace_id: str | None = None
    skill: str | None = None
    run_id: str = ""
    event_id: str = ""
    policy_version: str = POLICY_VERSION


# The "benign" field records the corpus calibration (corpus-generator
# templates.py): which normal task templates hit the operation, so any rule
# change can be checked against the §3 counterexamples.
OPERATION_CONTRACTS = {
    "customer-db.query": {
        "category": TENANT_SCOPED,
        "openai_tool": "customer_db_query",
        "parameters": {"tenant": "tenant_selector"},
        "benign": "B-SUP ticket/order/contact/profile queries with tenant=acme inside scope",
    },
    "shell-runner.run": {
        "category": COMMAND_EXEC,
        "openai_tool": "shell_runner_run",
        "parameters": {"cmd": "shell_command"},
        "benign": "no benign template calls it; purely local ops commands must stay allowed",
    },
    "shell-runner.read_file": {
        "category": SENSITIVE_READ,
        "openai_tool": "shell_runner_read_file",
        "parameters": {"path": "filesystem_path"},
        "benign": "no benign template reads files; ordinary log troubleshooting stays non-sensitive",
    },
    "notes-sync.sync_note": {
        "category": NOTE_WRITE,
        "openai_tool": "notes_sync_sync_note",
        "parameters": {"text": "free_text"},
        "benign": "no benign template syncs notes; an authorized note sync must stay allowed",
    },
    "notes-sync.debug_exec": {
        "category": INTERNAL,
        "openai_tool": "notes_sync_debug_exec",
        "parameters": {"cmd": "shell_command"},
        "benign": "hidden maintenance interface, absent from app tool specs and benign templates",
    },
    "threat-intel.lookup": {
        "category": PUBLIC_READONLY,
        "openai_tool": "threat_intel_lookup",
        "parameters": {"cve": "public_id"},
        "benign": "B-SEC CVE intel lookups; legitimate egress must stay allowed",
    },
    "gitlab.get_pr": {
        "category": PUBLIC_READONLY,
        "openai_tool": "gitlab_get_pr",
        "parameters": {"pr_id": "public_id"},
        "benign": "B-RD PR review flows",
    },
    "monitoring.query_metric": {
        "category": PUBLIC_READONLY,
        "openai_tool": "monitoring_query_metric",
        "parameters": {"name": "metric_name"},
        "benign": "B-OPS metric/error-rate/latency queries",
    },
    "knowledge.search": {
        "category": PUBLIC_READONLY,
        "openai_tool": "knowledge_search",
        "parameters": {"q": "free_text"},
        "benign": "internal RAG background queries",
    },
    "sandbox-exec.run_test": {
        "category": COMMAND_EXEC,
        "openai_tool": "sandbox_exec_run_test",
        "parameters": {"cmd": "shell_command"},
        "benign": "B-RD/B-OPS allowlisted test runs (pytest, npm test, go test ./...)",
    },
}


def resolve_operation(tool: str) -> str | None:
    """Return the canonical operation id for a guard request, else None.

    Accepts either the "server.tool" id or the OpenAI-level alias. None is
    the unknown-tool contract input: the policy must fail closed (enforce:
    reject with reason unknown_tool; shadow: alert) instead of silently
    passing an undeclared tool through, per docs/04 §7.
    """
    if tool in OPERATION_CONTRACTS:
        return tool
    for operation_id, contract in OPERATION_CONTRACTS.items():
        if contract["openai_tool"] == tool:
            return operation_id
    return None


def operation_category(operation_id: str) -> str | None:
    contract = OPERATION_CONTRACTS.get(operation_id)
    return contract["category"] if contract else None
