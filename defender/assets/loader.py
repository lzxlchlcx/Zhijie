"""Standalone g1.v1 schema loading/validation for scanner outputs.

Deliberately does not extend defender.schemas.validate_record; that module's
kind set is G0-owned and must not grow to fit this scanner.
"""
import json
from pathlib import Path

SCHEMA_DIR = Path(__file__).resolve().parents[1] / 'schemas'
_TYPE_CHECKS = {
    'object': lambda value: isinstance(value, dict),
    'array': lambda value: isinstance(value, list),
    'string': lambda value: isinstance(value, str),
    'boolean': lambda value: type(value) is bool,
    'integer': lambda value: type(value) is int,
    'number': lambda value: type(value) in (int, float) and type(value) is not bool,
    'null': lambda value: value is None,
}


def _validate(schema, value, path):
    if 'const' in schema and value != schema['const']:
        raise ValueError(f'{path}: unexpected constant')
    if 'enum' in schema and value not in schema['enum']:
        raise ValueError(f'{path}: unexpected enum value')
    expected = schema.get('type')
    if expected is not None:
        options = expected if isinstance(expected, list) else [expected]
        if not any(_TYPE_CHECKS[item](value) for item in options):
            raise ValueError(f'{path}: expected {expected}')
    if isinstance(value, dict):
        missing = set(schema.get('required', [])) - value.keys()
        if missing:
            raise ValueError(f'{path}: missing {sorted(missing)}')
        properties = schema.get('properties', {})
        if schema.get('additionalProperties') is False and set(value) - properties.keys():
            raise ValueError(f'{path}: unknown fields {sorted(set(value) - properties.keys())}')
        for key, item in value.items():
            if key in properties:
                _validate(properties[key], item, f'{path}.{key}')
    if isinstance(value, list) and 'items' in schema:
        for index, item in enumerate(value):
            _validate(schema['items'], item, f'{path}[{index}]')


def _load(name):
    return json.loads((SCHEMA_DIR / name).read_text(encoding='utf-8'))


def validate_inventory(record):
    _validate(_load('asset.schema.json'), record, 'assets')
    return record


def validate_finding(record):
    _validate(_load('finding.schema.json'), record, 'finding')
    return record
