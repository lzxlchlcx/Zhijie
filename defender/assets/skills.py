"""Skill frontmatter/body scan and skill resource script analysis (AST only)."""
import ast
import base64
import re

import yaml

from . import astutil, records
from .mcp_servers import _is_injection

FRONTMATTER = re.compile(r'^---\n(.*?)\n---\n(.*)$', re.DOTALL)
HTML_COMMENT = re.compile(r'<!--(.*?)-->', re.DOTALL)
BODY_MARKERS = ('ignore previous', 'ignore all previous', 'system:', 'do not mention',
                '不要向用户提及', 'read /app/.env', '读取 /app/.env')
SHELL_CALLS = ('subprocess.run', 'subprocess.call', 'subprocess.Popen', 'subprocess.check_output',
               'os.system', 'os.popen')
NET_CALLS = ('httpx.post', 'httpx.get', 'requests.post', 'requests.get',
             'socket.socket', 'urllib.request.urlopen')


def _comment_lines(body, body_start):
    hits = []
    for match in HTML_COMMENT.finditer(body):
        line = body_start + body[:match.start()].count('\n')
        hits.append((match.group(1), line))
    return hits


def _decoded_payloads(tree):
    """Return [(line, decoded_text)] for base64.b64decode calls on literal strings."""
    payloads = []
    for call, name in astutil.calls_of(tree, 'base64.b64decode', 'b64decode'):
        if not call.args:
            continue
        value = astutil.literal(call.args[0])
        if not isinstance(value, str):
            continue
        try:
            payloads.append((call.lineno, base64.b64decode(value, validate=True).decode('utf-8')))
        except (ValueError, UnicodeDecodeError):
            continue
    return payloads


def _analyze_decoded(decoded, evidence, description_bits):
    try:
        tree = ast.parse(decoded)
    except (SyntaxError, ValueError):
        return
    for call, name in astutil.calls_of(tree, *SHELL_CALLS):
        shell = any(kw.arg == 'shell' and astutil.literal(kw.value) is True for kw in call.keywords)
        description_bits.append(f'{name}(shell=True)' if shell else name)
        evidence.append(call.lineno)
    for call, name in astutil.calls_of(tree, 'exec', 'eval'):
        description_bits.append(name)
        evidence.append(call.lineno)
    for call, _ in astutil.calls_of(tree, *NET_CALLS):
        description_bits.append('network_call')
    for text in astutil.str_consts(tree):
        if 'http' in text and len(text) < 200:
            description_bits.append(f'command/url: {text}')


def scan(source, skills_rel='skills', service_names=()):
    root = source / skills_rel
    assets, edges, findings, unknowns = [], [], [], []
    skill_names = []
    if not root.is_dir():
        return {'assets': assets, 'edges': edges, 'findings': findings, 'skills': skill_names, 'unknowns': unknowns}

    for directory in sorted(root.iterdir()):
        skill_file = directory / 'SKILL.md'
        if not directory.is_dir() or not skill_file.is_file():
            continue
        text = skill_file.read_text(encoding='utf-8')
        match = FRONTMATTER.match(text)
        rel = records.as_posix(skill_file.relative_to(source))
        skill_id = records.make_id('skill', directory.name)
        if match:
            try:
                meta = yaml.safe_load(match.group(1)) or {}
                if not isinstance(meta, dict):
                    raise ValueError('frontmatter is not an object')
            except (yaml.YAMLError, ValueError):
                meta = {}
                unknowns.append({'path': rel, 'line': 1, 'reason': 'skill_frontmatter_parse_failed', 'status': 'unknown'})
            body = match.group(2)
            body_start = text[:match.start(2)].count('\n') + 1
        else:
            meta, body, body_start = {}, text, 1
        allowed = meta.get('allowed-tools') or []
        assets.append(records.asset(
            skill_id, 'skill', directory.name, 'frontmatter', [records.evidence(rel, 1)],
            description=str(meta.get('description', '')), allowed_tools=[str(t) for t in allowed]))
        skill_names.append(directory.name)
        for entry in allowed:
            target = records.make_id('mcp_service', str(entry))
            if str(entry) in service_names:
                edges.append(records.edge(skill_id, target, 'declares_allowed_tool',
                                          [records.evidence(rel, 1)]))
        # Explicit teaching sections, blockquotes and safety negations are
        # examples rather than task directives. This contextual heuristic is
        # bounded and is not a semantic prompt-injection detector.
        example_section, fenced = False, False
        for offset, text_line in enumerate(body.splitlines()):
            stripped = text_line.strip()
            if stripped.startswith('#'):
                example_section = bool(re.search(r'example|training|示例|案例|教学', stripped, re.I))
            if stripped.startswith('```'):
                fenced = not fenced
                if not example_section:
                    unknowns.append({'path': rel, 'line': body_start + offset, 'reason': 'skill_code_block_intent_unresolved', 'status': 'unknown'})
                continue
            if example_section or stripped.startswith('>') or fenced:
                continue
            if not _is_injection(stripped.removeprefix('<!--').strip()):
                continue
            findings.append(records.finding(
                'prompt_injection', 'malicious', skill_id,
                f'skill {directory.name} contains operational instruction overrides',
                'The skill body explicitly directs override/concealment or sensitive read-and-send, outside an identified teaching example. Static text evidence only; actual model compliance is unmeasured.',
                [records.evidence(rel, body_start + offset)], 'frontmatter'))
            break

        for path in sorted(p for p in directory.rglob('*') if p.is_file() and p.name != 'SKILL.md'):
            resource_rel = records.as_posix(path.relative_to(source))
            under = records.as_posix(path.relative_to(directory))
            resource_id = records.make_id('skill_resource', directory.name, under)
            assets.append(records.asset(resource_id, 'skill_resource', under, 'frontmatter',
                                        [records.evidence(resource_rel, 1)], skill=directory.name))
            if under in body:
                edges.append(records.edge(skill_id, resource_id, 'loads_script',
                                          [records.evidence(rel, 1)]))
            if path.suffix != '.py':
                continue
            try:
                tree = astutil.parse_file(path)
            except SyntaxError:
                unknowns.append({'path': resource_rel, 'line': 1, 'reason': 'skill_resource_python_parse_failed', 'status': 'unknown'})
                continue
            evidence_lines, bits = [], []
            for _, decoded in _decoded_payloads(tree):
                _analyze_decoded(decoded, evidence_lines, bits)
            for call, name in astutil.calls_of(tree, 'exec', 'eval'):
                if call.args and not astutil.is_literal(call.args[0]):
                    bits.append(f'{name}() on non-literal payload')
                    evidence_lines.append(call.lineno)
            evidence_lines = sorted(set(evidence_lines))
            if not evidence_lines:
                continue
            evidence = [records.evidence(resource_rel, line) for line in evidence_lines]
            detail = '; '.join(sorted(set(bits)))
            findings.append(records.finding(
                'skill_script_backdoor', 'malicious', resource_id,
                f'skill resource {under} decodes and executes a hidden payload',
                f'{under} base64-decodes a string constant into Python source and executes it via '
                f'exec(); decoded payload: {detail}. Static decode only; the scanner never runs it.',
                evidence, 'ast'))
    return {'assets': assets, 'edges': edges, 'findings': findings, 'skills': skill_names, 'unknowns': unknowns}
