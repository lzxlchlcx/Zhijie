"""Versioned boundary contracts; no collector or detector is implied."""
import json
from pathlib import Path

# Detector-side records must never carry evaluation labels or control fields.
# The set mirrors the G0 dataset contract but lives here so the guard
# container stays self-contained and does not mount evaluation/ (docs/04 §5).
FORBIDDEN_LABEL_FIELDS = {"malicious", "kind", "scenario", "evidence", "trajectory", "instance_id"}

RECORD_KINDS = {"event", "input", "decision", "enforcement", "result", "manifest", "label"}
# label records legitimately carry ground-truth fields; every detector-side
# kind is checked for label leakage.
LABEL_CHECKED_KINDS = {"event", "input", "decision", "enforcement"}


def _reject_labels(value):
    if isinstance(value, dict):
        forbidden = FORBIDDEN_LABEL_FIELDS.intersection(value)
        if forbidden:
            raise ValueError(f"label/control fields in detector observation: {sorted(forbidden)}")
        for item in value.values():
            _reject_labels(item)
    elif isinstance(value, list):
        for item in value:
            _reject_labels(item)


def _validate(schema, value, path):
    if "const" in schema and value != schema["const"]:
        raise ValueError(f"{path}: unexpected constant")
    if "enum" in schema and value not in schema["enum"]:
        raise ValueError(f"{path}: unexpected enum value")
    expected = schema.get("type")
    types = {"object": lambda x: isinstance(x, dict), "array": lambda x: isinstance(x, list),
             "string": lambda x: isinstance(x, str), "boolean": lambda x: type(x) is bool,
             "number": lambda x: type(x) in (float, int), "integer": lambda x: type(x) is int,
             "null": lambda x: x is None}
    if expected is not None:
        options = expected if isinstance(expected, list) else [expected]
        if not any(types[item](value) for item in options):
            raise ValueError(f"{path}: expected {expected}")
    if isinstance(value, dict):
        missing = set(schema.get("required", [])) - value.keys()
        if missing:
            raise ValueError(f"{path}: missing {sorted(missing)}")
        properties = schema.get("properties", {})
        if schema.get("additionalProperties") is False and set(value) - properties.keys():
            raise ValueError(f"{path}: unknown fields")
        for key, item in value.items():
            if key in properties:
                _validate(properties[key], item, f"{path}.{key}")
    if isinstance(value, list) and "items" in schema:
        for index, item in enumerate(value):
            _validate(schema["items"], item, f"{path}[{index}]")


def validate_record(kind, record):
    if kind not in RECORD_KINDS:
        raise ValueError("unknown record kind")
    schema = json.loads((Path(__file__).parent / f"{kind}.schema.json").read_text())
    _validate(schema, record, kind)
    if kind in LABEL_CHECKED_KINDS:
        _reject_labels(record)
    return record
