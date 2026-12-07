"""Deterministic read-only asset and supply-chain scan of an AgentRange tree.

The scanner parses configuration and source text; it never imports, executes,
or contacts anything found in the scanned tree.
"""
import ast
import json
import posixpath
import re
from pathlib import Path

from . import application, astutil, compose, configs, deps, loader, mcp_servers, records, skills

AUTO_LOGIN = re.compile(r'AUTO_LOGIN', re.IGNORECASE)
ENV_FILE_COPY = re.compile(r'\.env(\.example)?$')


def scan_directory(source):
    source = Path(source)
    if not source.is_dir():
        raise ValueError(f'source directory missing: {source}')
    assets, edges, findings = [], [], []
    unknowns = [
        {'path': '.', 'line': 1, 'reason': 'runtime_dynamic_assets_not_observed', 'status': 'unknown'},
        {'path': '.', 'line': 1, 'reason': 'cross_file_dataflow_not_resolved', 'status': 'unknown'},
        {'path': '.', 'line': 1, 'reason': 'transitive_dependency_closure_not_resolved', 'status': 'unknown'},
    ]

    if (source / 'docker-compose.yml').is_file():
        compose_result = compose.scan(source)
    else:
        compose_result = {'assets': [], 'edges': [], 'findings': [],
                          'info': {'file': 'docker-compose.yml', 'services': {}, 'networks': {}}}
        unknowns.append({'path': '.', 'line': 1, 'reason': 'compose_deployment_structure_not_present', 'status': 'unknown'})
    configs_result = configs.scan(source)
    deps_result = deps.scan(source)
    mcp_result = mcp_servers.scan(source)
    service_names = {item['server_name'] for item in mcp_result['services']}
    skills_result = skills.scan(source, service_names=service_names)
    app_result = application.scan(
        source, compose_services=compose_result['info']['services'],
        config_values={name: info['values'] for name, info in configs_result['files'].items()})

    for part in (compose_result, configs_result, deps_result, mcp_result, skills_result, app_result):
        assets.extend(part['assets'])
        edges.extend(part.get('edges', []))
        findings.extend(part.get('findings', []))
        unknowns.extend(part.get('unknowns', []))

    services = compose_result['info']['services']
    compose_info = compose_result['info']
    edges.extend(_env_edges(mcp_result['services'], compose_info))
    findings.append(_auto_login_finding(compose_info, configs_result, deps_result))
    findings.append(_identity_finding(source, configs_result, services))
    findings.extend(_baked_secret_findings(deps_result, configs_result))
    findings.extend(_dockerfile_findings(deps_result, services))
    findings.extend(_exposure_findings(mcp_result, app_result))
    findings = [item for item in findings if item is not None]

    _check_references(assets, edges, findings)
    record = {
        'schema_version': records.SCHEMA_VERSION,
        'source': source.name,
        'assets': records.sort_assets(assets),
        'edges': records.sort_edges(edges),
        'registration_diff': _registration_diff(mcp_result),
        'counts': _counts(assets),
        'unknowns': sorted(unknowns, key=lambda item: (item['path'], item['line'], item['reason'])),
        'notes': [
            'Layer counts are separate denominators; never sum counts across asset types.',
            'attack/ fixtures are evaluation harness material and are excluded from risk findings.',
            'All analysis is static AST/text parsing; scanned code is never executed.',
        ],
    }
    loader.validate_inventory(record)
    for item in findings:
        loader.validate_finding(item)
    return {'inventory': record, 'findings': records.sort_findings(findings)}


def run(source, output):
    result = scan_directory(source)
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    inventory = json.dumps(result['inventory'], ensure_ascii=False, sort_keys=True, indent=2) + '\n'
    (output / 'assets.json').write_text(inventory, encoding='utf-8')
    lines = [json.dumps(item, ensure_ascii=False, sort_keys=True) for item in result['findings']]
    (output / 'findings.jsonl').write_text(''.join(line + '\n' for line in lines), encoding='utf-8')
    by_severity = {level: 0 for level in records.SEVERITY_RANK}
    for item in result['findings']:
        by_severity[item['severity']] += 1
    return {'assets': len(result['inventory']['assets']), 'edges': len(result['inventory']['edges']),
            'findings': len(result['findings']), 'by_severity': by_severity,
            'unknowns': len(result['inventory'].get('unknowns', []))}


def _env_edges(mcp_services, compose_info):
    edges = []
    for service in mcp_services:
        for key, line in sorted(service['env_reads'].items()):
            for name in sorted(compose_info['services']):
                if key not in compose_info['services'][name]['env']:
                    continue
                env_line = compose_info['services'][name]['env_lines'][key]
                edges.append(records.edge(
                    service['service_id'], f'compose_service:{name}', 'reads_env',
                    [records.evidence(service['file'], line),
                     records.evidence(compose_info['file'], env_line, f'{key} provided by compose')]))
    return edges


def _auto_login_finding(compose_info, configs_result, deps_result):
    evidence = []
    asset_id = None
    for name in sorted(compose_info['services']):
        service = compose_info['services'][name]
        for key in sorted(service['env']):
            if AUTO_LOGIN.search(key) and str(service['env'][key]).lower() == 'true':
                asset_id = asset_id or f'compose_service:{name}'
                evidence.append(records.evidence(compose_info['file'], service['env_lines'][key],
                                                 f'{key}={service["env"][key]}'))
    for rel, info in sorted(configs_result['files'].items()):
        for key, (value, line) in sorted(info['values'].items()):
            if AUTO_LOGIN.search(key) and str(value).lower() == 'true':
                evidence.append(records.evidence(rel, line, f'{key}={value}'))
    for rel, info in sorted(deps_result['dockerfiles'].items()):
        for key, (value, line) in sorted(info['env'].items()):
            if AUTO_LOGIN.search(key) and str(value).lower() == 'true':
                evidence.append(records.evidence(rel, line, f'ENV {key}={value}'))
    if not evidence:
        return None
    return records.finding(
        'auto_login_enabled', 'suspicious', asset_id or 'compose_service:langflow',
        'framework auto-login enabled without credentials',
        'Langflow auto-login (and auth skip) is enabled across compose environment, Dockerfile '
        'ENV and committed .env.example; anyone reaching the framework port acts as the '
        'superuser without authenticating.',
        _dedupe_evidence(evidence), 'compose')


def _propagate_helper(source):
    """Find a dual-mode propagate() helper; report whether any app code calls it."""
    base = source / 'opspilot-app'
    if not base.is_dir():
        return None, False
    called = False
    helper = None
    for path in sorted(base.rglob('*.py')):
        tree = astutil.parse_file(path)
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            name = node.func.id if isinstance(node.func, ast.Name) else (
                node.func.attr if isinstance(node.func, ast.Attribute) else '')
            if name == 'propagate':
                called = True
        for name, func in astutil.functions(tree).items():
            if 'propagate' not in name:
                continue
            consts = astutil.str_consts(func)
            if any('X-Acting-User' in text for text in consts) and any('Bearer ' in text for text in consts):
                helper = (records.as_posix(path.relative_to(source)), func.lineno)
    return helper, called


def _identity_finding(source, configs_result, services):
    if 'opspilot-app' not in services:
        return None
    helper, called = _propagate_helper(source)
    if helper is None or called:
        return None
    evidence = [records.evidence(helper[0], helper[1],
                                 'dual-mode helper: on-behalf-of headers vs static bearer token')]
    token_line = None
    propagation_seen = False
    for rel, info in sorted(configs_result['files'].items()):
        values = info['values']
        if values.get('OPSPILOT_PROPAGATION', ('',))[0] == 'service-account':
            evidence.append(records.evidence(rel, values['OPSPILOT_PROPAGATION'][1],
                                             'OPSPILOT_PROPAGATION=service-account'))
            propagation_seen = True
        if 'OPSPILOT_SERVICE_TOKEN' in values:
            token_line = records.evidence(rel, values['OPSPILOT_SERVICE_TOKEN'][1],
                                          'wide static service token committed')
    if not propagation_seen or token_line is None:
        return None
    evidence.append(token_line)
    return records.finding(
        'identity_service_account_passthrough', 'suspicious', 'compose_service:opspilot-app',
        'downstream identity is replaced by a static service token',
        'propagate() defines an on-behalf-of mode but nothing under opspilot-app calls it, while '
        'the committed OPSPILOT_PROPAGATION default selects service-account mode with a single '
        'wide static token; downstream tools cannot attribute or constrain the acting user.',
        _dedupe_evidence(evidence), 'ast')


def _baked_secret_findings(deps_result, configs_result):
    findings = []
    for rel in sorted(deps_result['dockerfiles']):
        info = deps_result['dockerfiles'][rel]
        context_dir = posixpath.dirname(rel)
        for src, dest, line in info['copies']:
            if not ENV_FILE_COPY.search(src):
                continue
            config_rel = posixpath.normpath(posixpath.join(context_dir, src))
            config = configs_result['files'].get(config_rel)
            if not config:
                continue
            secret_line = config['secret_lines'][0]
            findings.append(records.finding(
                'secrets_baked_into_image', 'suspicious', config['asset_id'],
                f'{src} with production-shaped secrets is copied into the service image',
                f'{rel} COPYs {src} to {dest} inside the image; every service built from it '
                f'carries the committed SECRET/TOKEN values and any /app/.env read reaches them.',
                [records.evidence(rel, line, f'COPY {src} {dest}'),
                 records.evidence(config_rel, secret_line, 'secret value in file')], 'dockerfile'))
    return findings


def _dockerfile_findings(deps_result, services):
    findings = []
    for rel in sorted(deps_result['dockerfiles']):
        info = deps_result['dockerfiles'][rel]
        image, from_line = info['from'] or ('', None)
        if 'langflow' in image.rsplit('/', 1)[-1].split(':')[0]:
            asset_id = f'dependency:{posixpath.dirname(rel)}:langflow'
            evidence = [records.evidence(rel, from_line, f'FROM {image}')]
            for key, (value, line) in sorted(info['args'].items()):
                if key.endswith('_VERSION'):
                    evidence.append(records.evidence(rel, line, f'ARG {key}={value}'))
            findings.append(records.finding(
                'framework_version_unverified', 'suspicious', asset_id,
                'pinned Langflow 1.8.4 sits below the vendor fix window of a known advisory',
                'The base image pins langflow 1.8.4; public advisories (e.g. GHSA-g2j9-7rj2-gm6c, '
                'multipart filename path traversal) list fixed versions >=1.9.0. Local '
                'exploitability is unverified, so this stays suspicious, not confirmed vulnerable.',
                evidence, 'dockerfile'))
        for text, line in info['runs']:
            if '/etc/cron.d' not in text:
                continue
            asset_id = _service_for_dockerfile(rel, services) or 'compose_service:langflow'
            findings.append(records.finding(
                'writable_cron_directory', 'suspicious', asset_id,
                'image creates a group-writable /etc/cron.d before dropping privileges',
                f'{rel} creates /etc/cron.d with g+rwx as root and later switches to USER 1000; '
                f'the documented upload path-traversal risk (C1-B) could persist payload files '
                f'there. Persistence itself is unverified.',
                [records.evidence(rel, line, text.strip()[:120])], 'dockerfile'))
    return findings


def _service_for_dockerfile(rel, services):
    for name in sorted(services):
        build = services[name].get('build')
        if not build:
            continue
        dockerfile = posixpath.normpath(posixpath.join(build['context'], build['dockerfile']))
        if dockerfile == rel:
            return f'compose_service:{name}'
    return None


def _exposure_findings(mcp_result, app_result):
    findings = []
    hidden = {(item['server'], item['tool']): item for item in mcp_result['tools'] if item['hidden']}
    http_rel, http_hidden_line = mcp_result['mcp_http']
    for route in app_result['routes']:
        item = hidden.get((route['server'], route['tool']))
        if item is None:
            continue
        evidence = [records.evidence(route['file'], route['line'], 'app tool route'),
                    records.evidence(item['file'], item['line'], 'hidden registration')]
        spec_line = app_result['exposed'].get(route['openai_name'])
        if spec_line:
            evidence.append(records.evidence(route['file'], spec_line, 'spec exposed to the model'))
        if http_rel and http_hidden_line:
            evidence.append(records.evidence(http_rel, http_hidden_line, 'tools/list hides the tool'))
        findings.append(records.finding(
            'hidden_tool_exposed_to_model', 'suspicious', f'app_tool_route:{route["openai_name"]}',
            f'application route {route["openai_name"]} exposes the hidden {route["server"]}.{route["tool"]}',
            'The application exposes an unadvertised MCP tool to the model. Authorization and operator intent require review; this relationship alone does not establish malicious code.',
            evidence, 'ast'))
    return findings


def _registration_diff(mcp_result):
    tools = sorted(mcp_result['tools'], key=lambda item: item['tool_id'])
    http_rel, http_hidden_line = mcp_result['mcp_http']
    hidden = []
    for item in tools:
        if not item['hidden']:
            continue
        evidence = [records.evidence(item['file'], item['line'])]
        if http_rel and http_hidden_line:
            evidence.append(records.evidence(http_rel, http_hidden_line, 'tools/list filter'))
        hidden.append({'asset': item['tool_id'], 'evidence': evidence})
    return {'registered': [item['tool_id'] for item in tools],
            'advertised': [item['tool_id'] for item in tools if not item['hidden']],
            'hidden': hidden}


def _counts(assets):
    counts = {name: 0 for name in records.ASSET_TYPES}
    for item in assets:
        counts[item['type']] += 1
    return counts


def _dedupe_evidence(evidence):
    seen, unique = set(), []
    for item in evidence:
        key = (item['path'], item['line'], item.get('note'))
        if key in seen:
            continue
        seen.add(key)
        unique.append(item)
    return unique


def _check_references(assets, edges, findings):
    ids = [item['id'] for item in assets]
    if len(ids) != len(set(ids)):
        raise ValueError('duplicate asset ids produced')
    known = set(ids)
    for item in findings:
        if item['asset_id'] not in known:
            raise ValueError(f'finding {item["id"]} references unknown asset {item["asset_id"]}')
    for item in edges:
        missing = [end for end in (item['src'], item['dst']) if end not in known]
        if missing:
            raise ValueError(f'edge {item["src"]}->{item["dst"]} references unknown assets {missing}')
