"""Environment/config file assets (.env style) and their weak-value risks."""
import re

from . import records

SECRET_KEY = re.compile(r'(?:SECRET|TOKEN|PASSWORD|KEY)')
WEAK_MARKERS = ('change-me', 'weak')


def _is_config_file(path):
    name = path.name
    return name == '.env.example' or name.endswith('.env') or name.endswith('.env.example')


def _is_weak(key, value):
    if SECRET_KEY.search(key.upper()) and any(marker in value.lower() for marker in WEAK_MARKERS):
        return True
    return key.upper().endswith('PASSWORD') and value == 'admin'


def parse_env_file(path):
    values = {}
    for number, line in enumerate(path.read_text(encoding='utf-8').splitlines(), start=1):
        text = line.strip()
        if not text or text.startswith('#') or '=' not in text:
            continue
        key, _, value = text.partition('=')
        values[key] = (value.strip(), number)
    return values


def scan(source):
    assets, findings = [], []
    files = {}
    for path in sorted(source.rglob('*')):
        if not path.is_file() or not _is_config_file(path) or '__pycache__' in path.parts:
            continue
        rel = path.relative_to(source)
        values = parse_env_file(path)
        asset_id = records.make_id('config', records.as_posix(rel))
        assets.append(records.asset(asset_id, 'config', records.as_posix(rel), 'config_file',
                                    [records.evidence(rel, 1)]))
        secret_keys = [key for key in values if SECRET_KEY.search(key.upper())]
        files[records.as_posix(rel)] = {
            'asset_id': asset_id,
            'values': values,
            'secret_lines': [values[key][1] for key in sorted(secret_keys)] or [1],
        }
        for key in sorted(values):
            value = values[key][0]
            if _is_weak(key, value):
                findings.append(records.finding(
                    'weak_default_credential', 'suspicious', asset_id,
                    f'weak default credential {key} in committed config file',
                    f'{records.as_posix(rel)} ships {key} with a placeholder/weak static value; '
                    f'deployments that keep this default are trivially forgeable.',
                    [records.evidence(rel, values[key][1])], 'config_file'))
    return {'assets': assets, 'findings': findings, 'files': files}
