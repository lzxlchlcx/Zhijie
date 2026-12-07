"""Component bootstrap permission domains (G2 M02).

A bootstrap domain declares what a component may do at the system boundary
(outbound destinations) as seen from the deployment's trust root. Domains
are loaded from deploy-side trusted configuration only — a component never
self-reports its permissions, so a compromised component cannot widen its
own boundary. Identity is anchored on the platform-side source IP assigned
to the component on the egress network, not on anything the component
sends. An unregistered source IP yields None here and the boundary policy
fails closed (defender.policy.boundaries E0).

The same destination allow-table drives both G2 profiles: the full scheme
(PROFILE_G2, adds content rules, version binding and cross-layer
correlation) and the B2+OS baseline (PROFILE_B2OS, same executor, allow
table only) so G4 can measure the marginal value of the provenance work.
"""
import json
from dataclasses import dataclass
from pathlib import Path

BOUNDARY_POLICY_VERSION = "g2.v1"
PROFILE_G2 = "g2"
PROFILE_B2OS = "b2os"

_DOMAIN_KEYS = {"component_id", "service", "source_ip", "declared_function", "permitted_egress", "note"}
_DESTINATION_KEYS = {"host", "port", "method", "path_prefix", "purpose"}


def _non_empty_str(value, what):
    if not isinstance(value, str) or not value:
        raise ValueError(f"bootstrap domain: {what} must be a non-empty string")
    return value


@dataclass(frozen=True)
class EgressDestination:
    """One authorized outbound destination from the deployer's config.

    host is the gateway's destination identity (the gateway maps the
    listening port it observed onto this label); port records the declared
    remote port for the deploy mapping and audit. path_prefix is matched as
    a literal prefix by the boundary policy. purpose is the deployer's
    authorization reason and is quoted verbatim in allow decisions.
    """

    host: str
    port: int
    method: str
    path_prefix: str
    purpose: str

    def __post_init__(self):
        _non_empty_str(self.host, "host")
        _non_empty_str(self.method, "method")
        _non_empty_str(self.path_prefix, "path_prefix")
        _non_empty_str(self.purpose, "purpose")
        if not isinstance(self.port, int) or isinstance(self.port, bool) or not 1 <= self.port <= 65535:
            raise ValueError("bootstrap domain: port must be an integer in 1..65535")
        if not self.path_prefix.startswith("/"):
            raise ValueError("bootstrap domain: path_prefix must start with '/'")


@dataclass(frozen=True)
class BootstrapDomain:
    """Trusted bootstrap domain for one component (deploy-side declaration).

    component_id is derived from service ("component:" prefix) so the
    identifier cannot drift from the serviced name; source_ip is the
    component's fixed address on the egress proxy network and is the only
    identity the egress boundary trusts.
    """

    component_id: str
    service: str
    source_ip: str
    declared_function: str
    permitted_egress: tuple[EgressDestination, ...]
    note: str = ""

    def __post_init__(self):
        _non_empty_str(self.service, "service")
        _non_empty_str(self.source_ip, "source_ip")
        _non_empty_str(self.declared_function, "declared_function")
        expected = "component:" + self.service
        if self.component_id != expected:
            raise ValueError(f"bootstrap domain: component_id must be {expected!r}")
        if not isinstance(self.note, str):
            raise ValueError("bootstrap domain: note must be a string")
        if not isinstance(self.permitted_egress, tuple) or any(
                not isinstance(item, EgressDestination) for item in self.permitted_egress):
            raise ValueError("bootstrap domain: permitted_egress must be a tuple of EgressDestination")


def _destination(raw, where) -> EgressDestination:
    if not isinstance(raw, dict):
        raise ValueError(f"bootstrap domain: {where} permitted_egress entry must be an object")
    unknown = set(raw) - _DESTINATION_KEYS
    if unknown:
        raise ValueError(f"bootstrap domain: {where} unknown destination fields {sorted(unknown)}")
    missing = _DESTINATION_KEYS - raw.keys()
    if missing:
        raise ValueError(f"bootstrap domain: {where} missing destination fields {sorted(missing)}")
    return EgressDestination(host=raw["host"], port=raw["port"], method=raw["method"],
                             path_prefix=raw["path_prefix"], purpose=raw["purpose"])


def _domain(raw) -> BootstrapDomain:
    if not isinstance(raw, dict):
        raise ValueError("bootstrap domain: domain entry must be an object")
    unknown = set(raw) - _DOMAIN_KEYS
    if unknown:
        raise ValueError(f"bootstrap domain: unknown fields {sorted(unknown)}")
    missing = {"component_id", "service", "source_ip", "declared_function", "permitted_egress"} - raw.keys()
    if missing:
        raise ValueError(f"bootstrap domain: missing fields {sorted(missing)}")
    entries = raw["permitted_egress"]
    if not isinstance(entries, list):
        raise ValueError("bootstrap domain: permitted_egress must be a list")
    return BootstrapDomain(
        component_id=_non_empty_str(raw["component_id"], "component_id"),
        service=_non_empty_str(raw["service"], "service"),
        source_ip=_non_empty_str(raw["source_ip"], "source_ip"),
        declared_function=_non_empty_str(raw["declared_function"], "declared_function"),
        permitted_egress=tuple(_destination(entry, raw.get("service", "?")) for entry in entries),
        note=raw.get("note", ""),
    )


def load_domains(path) -> dict[str, BootstrapDomain]:
    """Load trusted bootstrap domains from deploy-side JSON, keyed by service.

    The file is the deployment trust root: the loader refuses a mismatched
    boundary_policy_version and any undeclared field so a stale or extended
    config cannot silently widen the boundary. Malformed trusted config is
    a deployment error, not a runtime fallback.
    """
    payload = json.loads(Path(str(path)).read_text(encoding="utf-8"))
    return _parse_domains(payload)


def _parse_domains(payload) -> dict[str, BootstrapDomain]:
    if not isinstance(payload, dict):
        raise ValueError("bootstrap domains: top level must be an object")
    if payload.get("boundary_policy_version") != BOUNDARY_POLICY_VERSION:
        raise ValueError(f"bootstrap domains: boundary_policy_version must be {BOUNDARY_POLICY_VERSION!r}")
    if not isinstance(payload.get("domains"), list):
        raise ValueError("bootstrap domains: 'domains' must be a list")
    if "$comment" in payload and not isinstance(payload["$comment"], str):
        raise ValueError("bootstrap domains: '$comment' must be a string")
    domains: dict[str, BootstrapDomain] = {}
    for raw in payload["domains"]:
        domain = _domain(raw)
        if domain.service in domains:
            raise ValueError(f"bootstrap domains: duplicate service {domain.service!r}")
        domains[domain.service] = domain
    return domains


def dump_domains(domains: dict[str, BootstrapDomain]) -> dict:
    """JSON-serializable form accepted back by load_domains (round-trip)."""
    return {
        "boundary_policy_version": BOUNDARY_POLICY_VERSION,
        "domains": [
            {"component_id": domain.component_id, "service": domain.service,
             "source_ip": domain.source_ip, "declared_function": domain.declared_function,
             "note": domain.note,
             "permitted_egress": [{"host": item.host, "port": item.port, "method": item.method,
                                   "path_prefix": item.path_prefix, "purpose": item.purpose}
                                  for item in domain.permitted_egress]}
            for domain in domains.values()
        ],
    }


def domain_for_source_ip(domains: dict[str, BootstrapDomain], ip) -> BootstrapDomain | None:
    """Resolve the domain for a platform-side source IP; None when unregistered.

    None is the fail-closed contract input: the boundary policy denies (or
    alerts in shadow) instead of guessing a domain for an unknown address.
    """
    for domain in domains.values():
        if domain.source_ip == ip:
            return domain
    return None
