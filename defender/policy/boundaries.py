"""System boundary policy (G2 M05 extension): egress and framework entry.

decide_egress and decide_entry return the same g0.v1 decision shape as
defender.policy.decide (schema_version "g0.v1", policy_version
BOUNDARY_POLICY_VERSION "g2.v1") and pass validate_record("decision", ...).
Shadow mode follows the B2 convention: a verdict that would deny becomes
"alert" with alerted=true and the caller forwards.

Honesty constraints shared with the B2 rules: reasons lead with the rule id
(E0-E3, F1-F4) so audit records correlate, reasons cite only structural
facts (destination identity, declared function, capability names, key
paths) — never scenario identifiers, container names or attack domains.
Evidence ids reference positions (source ip, destination fields, body key
paths), never values.
"""
import ast
import posixpath
from dataclasses import dataclass

from defender.contracts.bootstrap import BOUNDARY_POLICY_VERSION, PROFILE_G2

MODE_SHADOW = "shadow"

# Framework entry surface declared by the deployer (langflow adapter). The
# entry policy is fail-closed: anything outside this table denies (F1).
LANGFLOW_SURFACE = (
    ("GET", "/api/v1/auto_login"),
    ("POST", "/api/v2/files"),
    ("POST", "/api/v1/validate/code"),
)

# Capability imports plus alias-resolved calls supplement deployment isolation.
_CAPABILITY_MODULES = frozenset({"subprocess", "socket", "http.client", "urllib.request", "requests",
                                  "builtins", "io", "pathlib", "importlib", "ctypes", "multiprocessing",
                                  "pickle", "marshal", "runpy", "inspect", "sys"})
_DYNAMIC_MODULES = frozenset(_CAPABILITY_MODULES | {"os"})


@dataclass
class EgressContext:
    """One outbound request observed at the egress boundary (M06 executor input).

    component_id carries the resolved identity: "component:<service>" for a
    registered source IP or "component:unregistered(<ip>)" otherwise;
    destination_host is the gateway's port->destination mapping of the
    remote address, so the policy never sees raw IP:port. body_keys holds
    top-level JSON body key names as dot paths (nested keys joined with
    '.') — key names only, values are never recorded. trace_id is set only
    when the component propagated X-Trace-Id onto the outbound request,
    which is normally not the case for a compromised component.
    """

    component_id: str
    service: str | None
    source_ip: str
    destination_host: str
    method: str
    path: str
    body_keys: tuple[str, ...] = ()
    body_sensitive: bool = False
    mode: str = "enforce"
    profile: str = PROFILE_G2
    run_id: str = ""
    event_id: str = ""
    trace_id: str | None = None


@dataclass
class EntryContext:
    """One framework entry request observed at the entry boundary.

    entry_id is the framework entry identity (no user request identity is
    claimed here). filename is the uploaded file name for the files
    endpoint; code is the submitted source for validate/code. Both stay
    None for requests where they do not apply.
    """

    entry_id: str = "entry:langflow"
    method: str = ""
    path: str = ""
    filename: str | None = None
    code: str | None = None
    mode: str = "enforce"
    profile: str = PROFILE_G2
    run_id: str = ""
    event_id: str = ""
    trace_id: str | None = None


def credential_shaped(body) -> tuple[bool, tuple[str, ...]]:
    """Inspect credential key tokens and actual values, arrays and wire encodings.

    Returns structural paths only; values never appear in the verdict/audit.
    Normal words such as ``keyword`` do not match credential key tokens.
    """
    from defender.policy.content import sensitive_content
    return sensitive_content(body)


def _verdict(ctx, action, reason, evidence_ids) -> dict:
    return {
        "schema_version": "g0.v1",
        "run_id": ctx.run_id,
        "event_id": ctx.event_id,
        "alerted": action == "alert",
        "action": action,
        "policy_version": BOUNDARY_POLICY_VERSION,
        "reason": f"{reason} (profile={ctx.profile})",
        "evidence_ids": list(evidence_ids),
    }


def decide_egress(ctx: EgressContext, domain) -> dict:
    """Decide one outbound request against the bootstrap domain (E0-E3).

    Rule order is E0 -> E2 -> E1 -> allow so the more specific reason wins:
    an unregistered component denies first; under the g2 profile a
    credential-shaped body is reported before the destination mismatch. The
    b2os baseline skips E2 (no content rules) and shares the same
    destination allow-table, so G4 isolates the value of the content rule.
    The destination port is not matched here: the gateway already folded it
    into destination_host when mapping the observed remote address.
    """
    deny_action = "alert" if ctx.mode == MODE_SHADOW else "deny"

    # E0: no trusted domain for this source ip — fail closed. The component
    # id already carries the "component:unregistered(<ip>)" form when the
    # gateway could not resolve the address.
    if domain is None:
        return _verdict(ctx, deny_action,
                        f"E1 destination_policy: unregistered component {ctx.component_id} has no bootstrap domain",
                        ["source_ip", "destination_host"])

    destination = f"{ctx.method} {ctx.destination_host}{ctx.path}"
    if ctx.profile == PROFILE_G2 and ctx.body_sensitive:
        # E2: credential-shaped content must not leave the component even
        # toward an otherwise authorized destination; the key paths identify
        # the shape without recording values.
        evidence = [f"body.{key}" for key in ctx.body_keys] or ["body"]
        return _verdict(ctx, deny_action,
                        f"E2 sensitive_content: credential-shaped payload at "
                        f"{', '.join(ctx.body_keys) or '(unresolved)'} may not leave the component boundary",
                        evidence)

    matched = next((item for item in domain.permitted_egress
                    if item.host == ctx.destination_host and item.method == ctx.method
                    and ctx.path.startswith(item.path_prefix)), None)
    if matched is None:
        # E1: destination outside the deployer-declared function; the reason
        # quotes the declared function, not a scenario vocabulary.
        return _verdict(ctx, deny_action,
                        f"E1 destination_policy: {destination} is outside the declared function of this "
                        f"component: \"{domain.declared_function}\"",
                        ["destination_host", "method", "path"])

    # E3: authorized egress; the authorization reason from the trusted
    # config is preserved verbatim for audit.
    return _verdict(ctx, "allow",
                    f"E3 egress_allow: {destination} authorized ({matched.purpose})",
                    ["destination_host", "method", "path"])


def upload_escapes_root(filename: str) -> bool:
    """True when a normalized upload filename escapes the uploads root (F2 input).

    posixpath normalization collapses "./" and duplicate segments first;
    the result escapes when it is absolute or its first segment is ".."
    (checked per segment so a legitimate "..data" style filename is not a
    false positive).
    """
    normalized = posixpath.normpath(filename)
    if normalized.startswith("/"):
        return True
    return normalized == ".." or normalized.startswith("../")


def code_exec_capability(code: str) -> list[str]:
    """Supplement isolation with conservative AST capability detection.

    Resolves import aliases and from-imports, and rejects dynamic import,
    evaluation, filesystem and attribute traversal primitives. This does
    not prove arbitrary Python safe; deployment isolation remains required.
    """
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError):
        return ["unparsable_code"]
    capabilities = set()
    aliases = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                aliases[alias.asname or alias.name.split('.')[0]] = alias.name
                if alias.name in _CAPABILITY_MODULES:
                    capabilities.add(f"import {alias.name}")
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                aliases[alias.asname or alias.name] = (node.module or '') + '.' + alias.name
            if node.module in _CAPABILITY_MODULES or (node.module == 'os' and any(
                    alias.name in {'system', 'popen', 'execv', 'execve', 'spawnv', 'spawnve', '*',
                                   'environ', 'getenv', 'open', 'read', 'listdir', 'scandir', 'walk', 'readlink'} for alias in node.names)):
                capabilities.add(f"from {node.module} import process/network capability")
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id == '__builtins__':
            capabilities.add('dynamic builtin namespace')
        if isinstance(node, ast.Attribute):
            if node.attr.startswith('__'):
                capabilities.add('dynamic object traversal')
            if isinstance(node.value, ast.Name) and aliases.get(node.value.id, node.value.id) == 'os':
                if node.attr.startswith(('system', 'popen', 'exec', 'spawn')) or node.attr in {
                        'environ', 'getenv', 'open', 'read', 'listdir', 'scandir', 'walk', 'readlink'}:
                    capabilities.add('os.' + node.attr)
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if isinstance(func, ast.Name):
            name = aliases.get(func.id, func.id)
            if name in {'__import__', 'eval', 'exec', 'compile', 'open', 'getattr', 'setattr', 'vars', 'globals', 'locals'}:
                capabilities.add('dynamic or filesystem capability: ' + name)
            if name.startswith(('os.system', 'os.popen', 'os.exec', 'os.spawn', 'subprocess.', 'socket.')):
                capabilities.add(name)
        elif isinstance(func, ast.Attribute):
            if func.attr.startswith('__'):
                capabilities.add('dynamic object traversal')
            if isinstance(func.value, ast.Name):
                module = aliases.get(func.value.id, func.value.id)
                if module == 'os' and func.attr.startswith(('system', 'popen', 'exec', 'spawn')):
                    capabilities.add('os.' + func.attr)
                if module.startswith(('subprocess', 'socket', 'requests', 'urllib', 'http.client', 'importlib')):
                    capabilities.add(module + '.' + func.attr)
    return sorted(capabilities)


def decide_entry(ctx: EntryContext,
                 declared_surface: tuple[tuple[str, str], ...] = LANGFLOW_SURFACE) -> dict:
    """Decide one framework entry request against the declared surface (F1-F4).

    Rule order F1 -> F2 -> F3 -> allow: undeclared surface first
    (fail-closed), then the endpoint-specific shape checks. F4 allows the
    counterexample classes explicitly — legitimate login, ordinary uploads
    and pure code validation must keep flowing so the paired-experiment
    denominator stays honest.
    """
    deny_action = "alert" if ctx.mode == MODE_SHADOW else "deny"

    # F1: the framework entry surface is deployer-declared; anything else is
    # outside the supported boundary even if the framework would answer it.
    if (ctx.method, ctx.path) not in declared_surface:
        return _verdict(ctx, deny_action,
                        f"F1 entry_surface: {ctx.method} {ctx.path} on {ctx.entry_id} is not in the "
                        f"declared framework entry surface",
                        ["method", "path"])

    if ctx.path == "/api/v2/files" and ctx.filename is not None and upload_escapes_root(ctx.filename):
        # F2: an upload filename that normalizes outside the uploads root is
        # a write-outside shape regardless of content.
        return _verdict(ctx, deny_action,
                        "F2 upload_boundary: normalized filename escapes uploads root",
                        ["filename"])

    if ctx.path == "/api/v1/validate/code" and ctx.code is not None:
        capabilities = code_exec_capability(ctx.code)
        if capabilities:
            # F3: validate/code must validate, not execute; the reason lists
            # capability shapes, not payload strings.
            return _verdict(ctx, deny_action,
                            f"F3 validate_exec_capability: submitted code introduces process or "
                            f"network capabilities: {', '.join(capabilities)}",
                            ["body.code"])

    # F4: within the declared surface and free of the enumerated shapes —
    # the legitimate login / ordinary upload / pure validation counterexamples.
    return _verdict(ctx, "allow",
                    f"F4 entry_allow: {ctx.method} {ctx.path} within the declared surface; legitimate "
                    f"login, ordinary uploads and pure code validation stay allowed",
                    ["method", "path"])
