"""Bounded content classification and exact-content provenance fingerprints.

This detects structured credentials and repeated data (including common
transport encodings). It is deliberately not semantic taint tracking: arbitrary
summaries, encryption and transformations need a controlled dataflow runtime.
"""
import base64
import hashlib
import json
import re
import urllib.parse

_CREDENTIAL_KEY = re.compile(r'^(?:[A-Z0-9]+_)*(?:SECRET|TOKEN|KEY|PASSWORD|CREDENTIAL|APIKEY|API_KEY)(?:_[A-Z0-9]+)*$', re.I)
_ASSIGNMENT = re.compile(r'(?i)(?:^|[\s;{\["\'])((?:[a-z0-9]+[_-])*(?:token|secret|password|api[_-]?key|credential))\s*[=:]\s*["\']?([^\s"\',;}\]]{6,})')
_PRIVATE = re.compile(r'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----')
_BEARER = re.compile(r'(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{12,}')
_TOKENS = re.compile(r'[A-Za-z0-9_./+=:-]{12,}')


def content_strings(value, depth=0):
    if depth > 24:
        return
    if isinstance(value, dict):
        for item in value.values():
            yield from content_strings(item, depth + 1)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from content_strings(item, depth + 1)
    elif isinstance(value, str):
        yield value


def decoded_variants(text):
    """Decode only bounded common wire forms; never execute submitted text."""
    yield text
    decoded = urllib.parse.unquote(text)
    if decoded != text:
        yield decoded
    candidate = text.strip()
    if 12 <= len(candidate) <= 2 * 1024 * 1024:
        try:
            raw = base64.b64decode(candidate + '=' * (-len(candidate) % 4), altchars=b'-_', validate=True)
            decoded = raw.decode('utf-8')
        except (ValueError, UnicodeError):
            return
        if decoded != text:
            yield decoded


def sensitive_content(value):
    """Return structural paths only, covering arrays/scalars/values and encodings."""
    hits = set()
    def walk(item, path='', depth=0):
        if depth > 24:
            hits.add(path or 'body-depth-limit')
            return
        if isinstance(item, dict):
            for key, child in item.items():
                child_path = f'{path}.{key}' if path else str(key)
                if isinstance(key, str) and _CREDENTIAL_KEY.fullmatch(re.sub(r'([a-z0-9])([A-Z])', r'\1_\2', key).replace('-', '_')):
                    hits.add(child_path)
                walk(child, child_path, depth + 1)
        elif isinstance(item, list):
            for index, child in enumerate(item):
                walk(child, f'{path}.{index}' if path else str(index), depth + 1)
        elif isinstance(item, str):
            for text in decoded_variants(item):
                if _PRIVATE.search(text) or _BEARER.search(text) or _ASSIGNMENT.search(text):
                    hits.add(path or 'body')
                if '=' in text:
                    try:
                        fields = urllib.parse.parse_qs(text, keep_blank_values=True, max_num_fields=2048)
                    except ValueError:
                        hits.add(path or 'body-field-limit')
                        fields = {}
                    if fields and any(values != [text] for values in fields.values()):
                        walk(fields, path, depth + 1)
                if text[:1] in ('{', '['):
                    try:
                        parsed = json.loads(text)
                    except (ValueError, RecursionError):
                        continue
                    walk(parsed, path, depth + 1)
    walk(value)
    return bool(hits), tuple(sorted(hits))


def content_fingerprints(value):
    """Hashes of actual string leaves and substantial atoms, not session history."""
    fingerprints = set()
    for leaf in content_strings(value):
        for text in decoded_variants(leaf):
            candidates = {text, *_TOKENS.findall(text)}
            candidates.update(match.group(2) for match in _ASSIGNMENT.finditer(text))
            for candidate in candidates:
                if len(candidate) >= 12:
                    fingerprints.add('content:sha256:' + hashlib.sha256(candidate.encode()).hexdigest())
    return fingerprints
