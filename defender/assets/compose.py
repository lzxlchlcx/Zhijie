"""Compose layer: services, networks, environment risks. Read-only PyYAML parse."""
import re

import yaml

from . import records

SECRET_KEY = re.compile(r'(?:SECRET|TOKEN|PASSWORD|KEY)')
WEAK_MARKERS = ('change-me', 'weak')


def _find_line(lines, pattern, start, end):
    compiled = re.compile(pattern)
    for index in range(start, end):
        if compiled.match(lines[index]):
            return index + 1
    return None


def _service_span(lines, name):
    """Return (1-based header line, 0-based exclusive end) of a top-level service block."""
    header = _find_line(lines, rf'^  {re.escape(name)}:\s*$', 0, len(lines))
    if header is None:
        raise ValueError(f'compose service {name} not found in file text')
    end = header  # 0-based index of the first line after the header
    while end < len(lines) and not re.match(r'^  \S', lines[end]):
        end += 1
    return header, end


def _key_line(lines, key, start, end):
    hit = _find_line(lines, rf'^\s+{re.escape(key)}\s*:', start, end)
    if hit:
        return hit
    hit = _find_line(lines, rf'^\s*-\s*{re.escape(key)}\s*=', start, end)
    if hit:
        return hit
    return _find_line(lines, r'^\s+environment\s*:', start, end)


def _env_pairs(raw):
    if isinstance(raw, dict):
        return {str(key): '' if value is None else str(value) for key, value in raw.items()}
    pairs = {}
    for item in raw or []:
        key, _, value = str(item).partition('=')
        pairs[key] = value
    return pairs


def _normalize_build(raw):
    if raw is None:
        return None
    if isinstance(raw, str):
        return {'context': raw, 'dockerfile': 'Dockerfile'}
    return {'context': str(raw.get('context', '.')),
            'dockerfile': str(raw.get('dockerfile', 'Dockerfile'))}


def _as_list(raw):
    if raw is None:
        return []
    if isinstance(raw, dict):
        return sorted(str(key) for key in raw)
    return sorted(str(item) for item in raw)


def _is_weak(key, value):
    if SECRET_KEY.search(key.upper()) and any(marker in value.lower() for marker in WEAK_MARKERS):
        return True
    return key.upper().endswith('PASSWORD') and value == 'admin'


def scan(source, compose_rel='docker-compose.yml'):
    path = source / compose_rel
    if not path.is_file():
        raise ValueError(f'compose file missing: {compose_rel}')
    try:
        data = yaml.safe_load(path.read_text(encoding='utf-8'))
    except yaml.YAMLError as exc:
        raise ValueError(f'invalid compose YAML in {compose_rel}: {exc}') from exc
    services = data.get('services') if isinstance(data, dict) else None
    if not isinstance(services, dict) or not services:
        raise ValueError(f'compose file {compose_rel} declares no services')
    lines = path.read_text(encoding='utf-8').splitlines()

    assets, edges, findings = [], [], []
    info = {'file': compose_rel, 'services': {}, 'networks': {}}
    for name in sorted(services):
        header, end = _service_span(lines, name)
        spec = services[name] or {}
        env = _env_pairs(spec.get('environment'))
        env_lines = {key: _key_line(lines, key, header, end) for key in env}
        build = _normalize_build(spec.get('build'))
        extra = {}
        if spec.get('image'):
            extra['image'] = str(spec['image'])
        if build:
            extra['build'] = build
        assets.append(records.asset(records.make_id('compose_service', name), 'compose_service',
                                    name, 'compose', [records.evidence(compose_rel, header)], **extra))
        info['services'][name] = {'line': header, 'env': env, 'env_lines': env_lines,
                                  'networks': _as_list(spec.get('networks')),
                                  'depends_on': _as_list(spec.get('depends_on')), 'build': build}
        for network in info['services'][name]['networks']:
            edges.append(records.edge(
                f'compose_service:{name}', f'network:{network}', 'joins',
                [records.evidence(compose_rel, _key_line(lines, 'networks', header, end))]))
        for dep in info['services'][name]['depends_on']:
            dep_line = _find_line(lines, rf'^\s+{re.escape(dep)}\s*:\s*$', header, end)
            edges.append(records.edge(
                f'compose_service:{name}', f'compose_service:{dep}', 'depends_on',
                [records.evidence(compose_rel, dep_line or header)]))
        for key in sorted(env):
            if not _is_weak(key, env[key]):
                continue
            findings.append(records.finding(
                'weak_default_credential', 'suspicious', f'compose_service:{name}',
                f'weak default credential {key} in compose environment',
                f'service {name} sets {key} to a placeholder/weak static value in the compose '
                f'environment; anyone with repository read access can forge dependent credentials.',
                [records.evidence(compose_rel, env_lines[key])], 'compose'))

    for name in sorted(data.get('networks') or {}):
        line = _find_line(lines, rf'^  {re.escape(name)}:\s*$', 0, len(lines))
        spec = (data['networks'][name] or {})
        extra = {'driver': str(spec['driver'])} if isinstance(spec, dict) and spec.get('driver') else {}
        assets.append(records.asset(records.make_id('network', name), 'network', name, 'compose',
                                    [records.evidence(compose_rel, line or 1)], **extra))
        info['networks'][name] = line or 1
    return {'assets': assets, 'edges': edges, 'findings': findings, 'info': info}
