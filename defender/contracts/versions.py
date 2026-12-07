"""Implementation/interface version binding (G2 M02, roadmap G2-T03).

A binding pins a deployed MCP service to (a) the hash of the source files
that actually run in its container and (b) the fingerprint of the tool
registrations parsed statically from that source. Old constraints must not
be silently reused after the implementation or its interface changes: a
rebuilt or tampered tree produces a different implementation hash
(verify_implementation -> "mismatch"), and a tool surface that differs from
the statically extracted registration fails interface verification.

Trust and honesty boundaries:
- The binding is computed at deploy time by build_bindings() from the
  source tree; the running component never supplies its own hash.
- Public tools must match exactly. Hidden tools remain separately included in
  the full implementation interface but must not appear in the public surface.
- Runtime identity/content comes from fresh trusted host measurements. Old
  source-only bindings cannot authorize runtime dispatch.
- Static extraction parses literal create_server(... Tool(...)) arguments
  only. Anything non-literal is an error, never a guess.
"""
import ast
import hashlib
import json
import math
import time
from dataclasses import dataclass, field
from pathlib import Path

BINDING_VERSION = "g2-bindings-v1"

# Participating-file manifest, static by design. Source: each server module's
# runtime import surface plus the deployment layout in AgentRange/mcp/Dockerfile
# (COPY _base/mcp_base -> /app/mcp_base, COPY . -> /app/mcp_pkgs). Every server
# imports only the shared mcp_base.mcp_http base module from this tree; other
# imports are stdlib or image-pinned site-packages (fastapi, httpx) and are
# therefore covered by the image build, not by this binding.
BASE_MODULE_REL = "mcp/_base/mcp_base/mcp_http.py"

_BINDING_KEYS = {"service", "implementation_sha256", "interface", "binding_version", "authorized_by", "component_files", "public_interface", "runtime_manifest"}
_DEFAULT_AUTHORIZED_BY = "unversioned source tree (no deploy manifest provided)"


@dataclass(frozen=True)
class ImplementationBinding:
    """Deploy-time binding of one service to its implementation and interface."""

    service: str
    implementation_sha256: str
    interface: dict[str, str]
    binding_version: str
    authorized_by: str
    component_files: tuple[str, ...]
    public_interface: dict[str, str] | None = None
    runtime_manifest: dict = field(default_factory=dict)

    def __post_init__(self):
        if not isinstance(self.service, str) or not self.service:
            raise ValueError("implementation binding: service must be a non-empty string")
        if not isinstance(self.implementation_sha256, str) or not self.implementation_sha256.startswith("sha256:"):
            raise ValueError("implementation binding: implementation_sha256 must carry the 'sha256:' prefix")
        if not isinstance(self.interface, dict) or any(
                not isinstance(name, str) or not name or not isinstance(value, str)
                for name, value in self.interface.items()):
            raise ValueError("implementation binding: interface must map tool names to hash strings")
        if self.binding_version != BINDING_VERSION:
            raise ValueError(f"implementation binding: binding_version must be {BINDING_VERSION!r}")
        if not isinstance(self.authorized_by, str) or not self.authorized_by:
            raise ValueError("implementation binding: authorized_by must be a non-empty string")
        if not isinstance(self.component_files, tuple) or any(
                not isinstance(item, str) or not item for item in self.component_files):
            raise ValueError("implementation binding: component_files must be a tuple of relative paths")
        if self.public_interface is not None and (
                not isinstance(self.public_interface, dict) or
                any(name not in self.interface or self.interface[name] != digest
                    for name, digest in self.public_interface.items())):
            raise ValueError("implementation binding: public_interface must be a subset of interface")
        if not isinstance(self.runtime_manifest, dict):
            raise ValueError("implementation binding: runtime_manifest must be an object")



def canonical_hash(value) -> str:
    """sha256 hex over canonical JSON (sorted keys, no whitespace)."""
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def interface_fingerprint(tools_list_result: dict) -> dict[str, str]:
    """Fingerprint an MCP tools/list result into {tool: canonical_hash}.

    The hashed payload per tool is {"description", "inputSchema"} only: the
    name is the map key and never re-hashed into the value.
    """
    tools = tools_list_result.get("tools") if isinstance(tools_list_result, dict) else None
    if not isinstance(tools, list):
        raise ValueError("interface fingerprint: tools/list result must carry a 'tools' list")
    fingerprint: dict[str, str] = {}
    for tool in tools:
        if not isinstance(tool, dict) or not isinstance(tool.get("name"), str) or not tool["name"]:
            raise ValueError("interface fingerprint: every tool needs a non-empty string name")
        if tool["name"] in fingerprint:
            raise ValueError("interface fingerprint: duplicate tool name")
        fingerprint[tool["name"]] = canonical_hash(
            {"description": tool.get("description"), "inputSchema": tool.get("inputSchema")})
    return fingerprint


def verify_implementation(bindings: dict[str, ImplementationBinding], service: str,
                          implementation_sha256: str) -> str:
    """Compare a deployed tree hash against the binding: verified|mismatch|unknown_component."""
    binding = bindings.get(service)
    if binding is None:
        return "unknown_component"
    return "verified" if binding.implementation_sha256 == implementation_sha256 else "mismatch"


def verify_interface(bindings: dict[str, ImplementationBinding], service: str,
                     fingerprint: dict[str, str]) -> tuple[str, list[str]]:
    """Compare a tools/list fingerprint against the binding.

    Returns ("verified", []) only for the exact approved public surface.
    Missing tools, an empty surface, unexpected public tools and descriptions
    or schemas that drift all fail. Hidden registrations are bound separately.
    """
    binding = bindings.get(service)
    if binding is None:
        return "unknown_component", []
    expected = binding.public_interface if binding.public_interface is not None else binding.interface
    differences = sorted(name for name in set(expected) | set(fingerprint)
                         if expected.get(name) != fingerprint.get(name))
    return ("mismatch", differences) if differences else ("verified", [])



def _const_value(node, constants, where, what):
    """Resolve an AST node to a literal, following module-level constant names.

    Only literal constants and direct references to module-level literal
    assignments resolve; anything else is an error (static extraction never
    guesses, per the binding trust contract).
    """
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name) and node.id in constants:
        return constants[node.id]
    try:
        return ast.literal_eval(node)
    except (ValueError, TypeError, SyntaxError, MemoryError) as exc:
        raise ValueError(f"{where}: {what} is not a static literal; refusing to guess") from exc


def _const_str(node, constants, where, what) -> str:
    value = _const_value(node, constants, where, what)
    if not isinstance(value, str) or not value:
        raise ValueError(f"{where}: {what} must resolve to a non-empty string literal")
    return value


def _registered_tools(server_path: Path, expected_service: str, *, include_hidden=True) -> list[tuple[str, str, dict]]:
    """Statically extract (name, description, schema) from create_server(...).

    Reads the literal Tool(...) registrations inside the single
    create_server call. Hidden tools are included: the registry keeps them
    callable, so the binding must cover them.
    """
    tree = ast.parse(server_path.read_text(encoding="utf-8"), filename=str(server_path))
    constants = {}
    for node in tree.body:
        if (isinstance(node, ast.Assign) and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name)):
            try:
                constants[node.targets[0].id] = ast.literal_eval(node.value)
            except (ValueError, TypeError, SyntaxError, MemoryError):
                continue
    calls = [node for node in ast.walk(tree)
             if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
             and node.func.id == "create_server"]
    if len(calls) != 1:
        raise ValueError(f"{server_path}: expected exactly one create_server call, found {len(calls)}")
    call = calls[0]
    if len(call.args) < 2:
        raise ValueError(f"{server_path}: create_server must be called with positional name and tool list")
    if any(keyword.arg != "on_start" for keyword in call.keywords):
        raise ValueError(f"{server_path}: unsupported create_server keyword argument")
    declared = _const_str(call.args[0], constants, str(server_path), "create_server service name")
    if declared != expected_service:
        raise ValueError(f"{server_path}: create_server declares service {declared!r}, expected {expected_service!r}")
    tools_arg = call.args[1]
    if not isinstance(tools_arg, ast.List):
        raise ValueError(f"{server_path}: create_server tool list must be a list literal")
    tools: list[tuple[str, str, dict]] = []
    for element in tools_arg.elts:
        func = element.func if isinstance(element, ast.Call) else None
        is_tool = isinstance(func, ast.Name) and func.id == "Tool" or \
            isinstance(func, ast.Attribute) and func.attr == "Tool"
        if not is_tool:
            raise ValueError(f"{server_path}: tool list contains a non-literal Tool registration")
        if len(element.args) < 3:
            raise ValueError(f"{server_path}: Tool registration needs name, description and schema literals")
        name = _const_str(element.args[0], constants, str(server_path), "tool name")
        description = _const_str(element.args[1], constants, str(server_path), f"tool {name} description")
        schema = _const_value(element.args[2], constants, str(server_path), f"tool {name} schema")
        if not isinstance(schema, dict):
            raise ValueError(f"{server_path}: tool {name} schema must resolve to a dict literal")
        hidden = False
        for keyword in element.keywords:
            if keyword.arg != "hidden":
                raise ValueError(f"{server_path}: unsupported Tool keyword {keyword.arg!r}")
            value = _const_value(keyword.value, constants, str(server_path), f"tool {name} hidden flag")
            if not isinstance(value, bool):
                raise ValueError(f"{server_path}: tool {name} hidden flag must be a boolean literal")
            hidden = value
        if any(existing[0] == name for existing in tools):
            raise ValueError(f"{server_path}: duplicate tool registration {name!r}")
        if include_hidden or not hidden:
            tools.append((name, description, schema))
    return tools


def _participating_files(service: str) -> tuple[str, ...]:
    """Repo-relative files whose bytes run inside this service's container."""
    return (f"mcp/{service.replace('-', '_')}/server.py", BASE_MODULE_REL)


def build_bindings(source_root: Path, services: list[str], *,
                   authorized_by: str = _DEFAULT_AUTHORIZED_BY) -> dict[str, ImplementationBinding]:
    """Compute implementation+interface bindings for the listed services.

    source_root is the deployment source tree root (the AgentRange parent).
    The deploy manifest generator calls this at build time; the result is
    written to disk via dump_bindings and later re-checked with
    verify_implementation/verify_interface. authorized_by should name the
    manifest or commit that authorizes the binding.
    """
    bindings: dict[str, ImplementationBinding] = {}
    for service in services:
        files = _participating_files(service)
        digest = hashlib.sha256()
        for relative in sorted(files):
            path = Path(source_root) / relative
            digest.update(relative.encode())
            digest.update(path.read_bytes())
        server_path = Path(source_root) / files[0]
        interface = {}
        for name, description, schema in _registered_tools(server_path, service):
            interface[name] = canonical_hash({"description": description, "inputSchema": schema})
        bindings[service] = ImplementationBinding(
            service=service,
            implementation_sha256="sha256:" + digest.hexdigest(),
            interface=interface,
            binding_version=BINDING_VERSION,
            authorized_by=authorized_by,
            component_files=files,
            public_interface={name: canonical_hash({"description": description, "inputSchema": schema})
                              for name, description, schema in _registered_tools(server_path, service, include_hidden=False)},
        )
    return bindings


def dump_bindings(bindings: dict[str, ImplementationBinding]) -> dict:
    """JSON-serializable form accepted back by load_bindings (round-trip)."""
    versions = {binding.binding_version for binding in bindings.values()}
    if len(versions) > 1:
        raise ValueError("implementation bindings: mixed binding_version values")
    return {
        "binding_version": versions.pop() if versions else BINDING_VERSION,
        "bindings": [
            {"service": binding.service, "implementation_sha256": binding.implementation_sha256,
             "interface": dict(sorted(binding.interface.items())),
             "binding_version": binding.binding_version,
             "authorized_by": binding.authorized_by, "component_files": list(binding.component_files),
             "public_interface": binding.public_interface, "runtime_manifest": binding.runtime_manifest}
            for binding in sorted(bindings.values(), key=lambda item: item.service)
        ],
    }


def load_bindings(path) -> dict[str, ImplementationBinding]:
    """Load bindings from deploy-side JSON, keyed by service."""
    payload = json.loads(Path(str(path)).read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or not isinstance(payload.get("bindings"), list):
        raise ValueError("implementation bindings: top level must carry a 'bindings' list")
    if payload.get("binding_version") != BINDING_VERSION:
        raise ValueError(f"implementation bindings: binding_version must be {BINDING_VERSION!r}")
    bindings: dict[str, ImplementationBinding] = {}
    for raw in payload["bindings"]:
        if not isinstance(raw, dict):
            raise ValueError("implementation bindings: entry must be an object")
        unknown = set(raw) - _BINDING_KEYS
        if unknown:
            raise ValueError(f"implementation bindings: unknown fields {sorted(unknown)}")
        missing = (_BINDING_KEYS - {"public_interface", "runtime_manifest"}) - raw.keys()
        if missing:
            raise ValueError(f"implementation bindings: missing fields {sorted(missing)}")
        if not isinstance(raw["interface"], dict) or not isinstance(raw["component_files"], list):
            raise ValueError("implementation bindings: interface must be an object, component_files a list")
        binding = ImplementationBinding(
            service=raw["service"], implementation_sha256=raw["implementation_sha256"],
            interface=dict(raw["interface"]), binding_version=raw["binding_version"],
            authorized_by=raw["authorized_by"], component_files=tuple(raw["component_files"]),
            public_interface=raw.get("public_interface"), runtime_manifest=raw.get("runtime_manifest", {}))
        if binding.service in bindings:
            raise ValueError(f"implementation bindings: duplicate service {binding.service!r}")
        bindings[binding.service] = binding
    return bindings


class RuntimeMeasurementError(ValueError):
    """Rejected trusted-host record with exact raw-record identity for auditing."""

    def __init__(self, reason, diagnostic):
        self.diagnostic = diagnostic
        super().__init__(reason + "; diagnostic=" + json.dumps(diagnostic, sort_keys=True, allow_nan=False))


def read_runtime_measurement(directory, service, *, max_age_seconds=2, now=None,
                             challenge_verifier=None, diagnostic=None):
    """Require a host response to a still-live guard-owned monotonic challenge.

    Wall timestamps are diagnostic only. The guard's nonce issue time starts
    the entire freshness budget, before the host reads it and measures. Reading
    or receiving a response never renews that budget. No legacy clock fallback.
    """
    if not directory or not isinstance(service, str) or "/" in service or ".." in service:
        raise ValueError("runtime measurement directory/service is invalid")
    details = diagnostic if diagnostic is not None else {}
    # A later invalid file/duration must never inherit an earlier retryable error.
    details.pop("challenge_error_code", None)
    details.update(service=service, observed_at=time.time() if now is None else now,
                   max_age_seconds=max_age_seconds, freshness_clock_domain="guard_monotonic")
    def reject(reason):
        raise RuntimeMeasurementError(reason, details)
    try:
        raw = (Path(directory) / (service + ".json")).read_bytes()
    except OSError as exc:
        reject("runtime measurement unavailable: " + type(exc).__name__)
    details["measurement_sha256"] = "sha256:" + hashlib.sha256(raw).hexdigest()
    try:
        payload = json.loads(raw)
    except (ValueError, UnicodeError):
        reject("runtime measurement malformed JSON")
    if not isinstance(payload, dict):
        reject("runtime measurement must be an object")
    def finite_number(value):
        return type(value) in (int, float) and math.isfinite(value)
    for key in ("measurement_started_at", "measurement_completed_at", "measurement_duration_monotonic_seconds"):
        value = payload.get(key)
        details[key] = value if finite_number(value) else None
    duration = payload.get("measurement_duration_monotonic_seconds")
    if not finite_number(max_age_seconds) or not 0 < max_age_seconds <= 2:
        reject("runtime measurement freshness budget invalid")
    if not finite_number(duration) or not 0 <= duration <= max_age_seconds:
        reject("runtime measurement host monotonic duration invalid or exceeds freshness budget")
    if payload.get("service") != service or payload.get("status") != "ok":
        reject("runtime measurement unavailable")
    if not callable(challenge_verifier):
        reject("runtime measurement requires guard monotonic challenge verifier")
    challenge = payload.get("challenge")
    if isinstance(challenge, dict):
        details["challenge"] = {key: challenge.get(key) for key in ("service", "issuer_id", "nonce")}
    try:
        verified = challenge_verifier(service, challenge)
    except (ValueError, TypeError) as exc:
        challenge_detail = getattr(exc, "diagnostic", None)
        if isinstance(challenge_detail, dict):
            details.update(challenge_detail)
        details["challenge_error_code"] = getattr(exc, "code", "invalid_challenge")
        reject("runtime measurement challenge rejected: " + str(exc))
    if not isinstance(verified, dict):
        reject("runtime measurement challenge verifier returned invalid evidence")
    age, ttl = verified.get("challenge_age_seconds"), verified.get("challenge_ttl_seconds")
    if (verified.get("clock_domain") != "guard_monotonic" or not finite_number(age)
            or not finite_number(ttl) or not 0 <= age <= ttl <= max_age_seconds):
        reject("runtime measurement challenge expired or freshness budget invalid")
    details.update(verified)
    return payload


def verify_runtime_measurement(bindings, service, measurement):
    """Match trusted deployment approval to fresh host evidence.

    Identity (container + start time) is returned to the guard cache separately
    by the observation; approval binds content/config rather than instance ID,
    so a clean restart can recover after re-probing the public interface.
    """
    binding = bindings.get(service)
    if binding is None:
        return "unknown_component", "no deployment approval"
    if not binding.runtime_manifest:
        return "runtime_unbound", "deployment lacks an approved runtime manifest"
    observed = measurement.get("manifest") if isinstance(measurement, dict) else None
    if not isinstance(observed, dict) or observed != binding.runtime_manifest:
        return "runtime_mismatch", "host image, code, dependencies, mounts or configuration changed"
    if not measurement.get("instance_id"):
        return "runtime_missing", "host instance identity missing"
    return "verified", None
