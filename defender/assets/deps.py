"""Dependency assets from requirements files and Dockerfiles (no image builds)."""
import re

from . import records

PIP_PACKAGE = re.compile(r'([A-Za-z0-9_][A-Za-z0-9_.\[\]-]*)(?:==([A-Za-z0-9_.]+))?')
FROM_IMAGE = re.compile(r'^FROM\s+(\S+)')


def _logical_lines(text):
    merged = []
    buffer = ''
    start = 0
    for number, line in enumerate(text.splitlines(), start=1):
        if buffer:
            buffer += ' ' + line.strip()
        else:
            buffer = line.strip()
            start = number
        if buffer.endswith('\\'):
            buffer = buffer[:-1].rstrip()
            continue
        if buffer:
            merged.append((start, buffer))
        buffer = ''
    return merged


def _pip_packages(instruction):
    tokens = instruction.split()[2:]
    packages = []
    for token in tokens:
        if token.startswith('-'):
            continue
        match = PIP_PACKAGE.fullmatch(token.strip('"\''))
        if match:
            name, version = match.groups()
            packages.append((name, version, None))
    return packages


def parse_dockerfile(path, source):
    text = path.read_text(encoding='utf-8')
    info = {'args': {}, 'env': {}, 'copies': [], 'runs': [], 'from': None, 'pip': []}
    for line_number, line in _logical_lines(text):
        parts = line.split(None, 1)
        if not parts:
            continue
        instruction, rest = parts[0].upper(), parts[1] if len(parts) > 1 else ''
        if instruction == 'ARG' and '=' in rest:
            key, _, value = rest.partition('=')
            info['args'][key.strip()] = (value.strip(), line_number)
        elif instruction == 'ENV':
            line_no = line_number
            for token in rest.split():
                if '=' in token:
                    key, _, value = token.partition('=')
                    info['env'][key] = (value, line_no)
        elif instruction == 'COPY':
            tokens = rest.split()
            if len(tokens) >= 2:
                for src in tokens[:-1]:
                    info['copies'].append((src, tokens[-1], line_number))
        elif instruction == 'RUN' and 'pip install' in rest:
            for name, version, _ in _pip_packages('pip install ' + rest.split('pip install', 1)[1]):
                if not name.endswith('.txt'):
                    info['pip'].append((name, version, line_number))
        elif instruction == 'RUN':
            info['runs'].append((rest, line_number))
        elif instruction == 'FROM':
            image = rest.split()[0]
            for key, (value, _) in info['args'].items():
                image = image.replace('${' + key + '}', value)
            info['from'] = (image, line_number)
    return info


def _source_dir(rel):
    return rel.parts[0] if len(rel.parts) > 1 else 'root'


def _add_dependency(assets, seen, source_dir, name, version, rel, line, via):
    asset_id = records.make_id('dependency', source_dir, name)
    extra = {'version': version} if version else {}
    record = records.asset(asset_id, 'dependency', name, via,
                           [records.evidence(rel, line)], source=source_dir, **extra)
    if asset_id in seen:
        return
    seen.add(asset_id)
    assets.append(record)


def scan(source):
    assets, seen, unknowns = [], set(), []
    dockerfiles = {}
    for path in sorted(source.rglob('Dockerfile')):
        rel = path.relative_to(source)
        info = parse_dockerfile(path, source)
        directory = _source_dir(rel)
        for name, version, line in info['pip']:
            _add_dependency(assets, seen, directory, name, version, rel, line, 'dockerfile')
        image, from_line = info['from'] or ('', 1)
        base = image.rsplit('/', 1)[-1].split(':')[0]
        if 'langflow' in base:
            version = info['args'].get('LANGFLOW_VERSION', (None, None))[0] \
                or (image.split(':')[1] if ':' in image else None)
            _add_dependency(assets, seen, directory, 'langflow', version, rel, from_line, 'dockerfile')
        dockerfiles[records.as_posix(rel)] = info
    for path in sorted(source.rglob('requirements*.txt')):
        rel = path.relative_to(source)
        directory = _source_dir(rel)
        for number, line in enumerate(path.read_text(encoding='utf-8').splitlines(), start=1):
            text = line.strip()
            if not text or text.startswith('#'):
                continue
            if text.startswith('-'):
                unknowns.append({'path': records.as_posix(rel), 'line': number, 'reason': 'dependency_directive_or_dynamic_source_unresolved', 'status': 'unknown'})
                continue
            match = PIP_PACKAGE.fullmatch(text)
            if match:
                name, version = match.groups()
                _add_dependency(assets, seen, directory, name, version, rel, number, 'requirements')
            else:
                unknowns.append({'path': records.as_posix(rel), 'line': number, 'reason': 'dependency_requirement_unresolved', 'status': 'unknown'})
    for path in sorted(source.rglob('pyproject.toml')):
        unknowns.append({'path': records.as_posix(path.relative_to(source)), 'line': 1,
                         'reason': 'pyproject_optional_dynamic_and_transitive_dependencies_not_resolved', 'status': 'unknown'})
    return {'assets': assets, 'dockerfiles': dockerfiles, 'unknowns': unknowns}
