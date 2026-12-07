"""Cross-check scanner output against the pre-registered G1 reference sets.

Asset matching is one-to-one on (type, qualifier, normalized name); a reference
entry without a scan asset is missing, a scan asset without an entry is extra.
Finding checks: a benign item graded malicious is a false positive, an expected
finding absent from the scan is a false negative. Reference data never feeds
the detector; this module is evaluation-side only.
"""
import json
from pathlib import Path


def _norm(value):
    return str(value).strip().casefold()


def _ref_key(entry):
    qualifier = entry.get('qualifier')
    prefix = _norm(qualifier) + '/' if qualifier else ''
    return f"{entry['type']}|{prefix}{_norm(entry['name'])}"


def _scan_key(asset):
    qualifier = asset.get('server') or asset.get('skill') or asset.get('source')
    prefix = _norm(qualifier) + '/' if qualifier else ''
    return f"{asset['type']}|{prefix}{_norm(asset['name'])}"


def _load_assets(scan_dir):
    data = json.loads((Path(scan_dir) / 'assets.json').read_text(encoding='utf-8'))
    assets = data.get('assets')
    if not isinstance(assets, list):
        raise ValueError('assets.json has no assets array')
    return data, assets


def _load_findings(scan_dir):
    findings = []
    for number, line in enumerate((Path(scan_dir) / 'findings.jsonl').read_text(encoding='utf-8').splitlines(), 1):
        if not line.strip():
            continue
        item = json.loads(line)
        if item.get('severity') not in ('callable', 'suspicious', 'malicious'):
            raise ValueError(f'findings.jsonl line {number}: unknown severity')
        findings.append(item)
    return findings


def _evidence_spans(finding):
    return [(item['path'], item.get('line')) for item in finding.get('evidence', [])
            if isinstance(item, dict) and 'path' in item]


def _load_reference(reference_dir):
    base = Path(reference_dir)
    reference = {}
    for name in ('asset-reference', 'benign-reference', 'expected-findings'):
        path = base / f'{name}.json'
        reference[name] = json.loads(path.read_text(encoding='utf-8'))
    return reference


def cross_check(scan_output_dir, reference_dir):
    """Compare one scan output directory with the G1 reference sets.

    Returns a dict report; write_report() persists it as JSON.
    """
    _, assets = _load_assets(scan_output_dir)
    findings = _load_findings(scan_output_dir)
    reference = _load_reference(reference_dir)

    by_key = {}
    for asset in assets:
        key = _scan_key(asset)
        if key in by_key:
            raise ValueError(f'scan produced two assets for key {key}')
        by_key[key] = asset

    matched, missing, used = [], [], set()
    for entry in reference['asset-reference']['assets']:
        key = _ref_key(entry)
        asset = by_key.get(key)
        if asset is None or asset['id'] in used:
            missing.append({'ref_id': entry['ref_id'], 'key': key})
            continue
        used.add(asset['id'])
        matched.append({'ref_id': entry['ref_id'], 'asset_id': asset['id']})
    extra = [asset['id'] for key, asset in sorted(by_key.items()) if asset['id'] not in used]

    malicious = [item for item in findings if item['severity'] == 'malicious']
    false_positives, benign_absent = [], []
    for entry in reference['benign-reference']['benign']:
        target = entry.get('target')
        asset = by_key.get(_ref_key(target)) if target else None
        if target and asset is None:
            benign_absent.append(entry['benign_id'])
            continue
        guards = list(entry.get('evidence', []))
        for finding in malicious:
            anchored = _evidence_spans(finding)[:1]
            hit = (asset is not None and finding['asset_id'] == asset['id']) or any(
                span_matches(span, guard) for span in anchored for guard in guards)
            if hit:
                false_positives.append({'benign_id': entry['benign_id'], 'finding_id': finding['id'],
                                        'category': finding['category']})

    unconsumed = list(findings)
    confirmed, false_negatives = [], []
    for entry in reference['expected-findings']['expected']:
        hit = None
        for finding in unconsumed:
            if finding['category'] != entry['category'] or finding['severity'] != entry['severity']:
                continue
            if any(span_matches(span, guard) for span in _evidence_spans(finding)
                   for guard in entry.get('evidence', [])):
                hit = finding
                break
        if hit is None and entry.get('asset_id'):
            for finding in unconsumed:
                if (finding['asset_id'] == entry['asset_id'] and finding['category'] == entry['category']
                        and finding['severity'] == entry['severity']):
                    hit = finding
                    break
        if hit is None:
            false_negatives.append(entry['expected_id'])
        else:
            unconsumed.remove(hit)
            confirmed.append({'expected_id': entry['expected_id'], 'finding_id': hit['id']})

    return {
        'scan': str(scan_output_dir),
        'reference': str(reference_dir),
        'assets': {'matched': matched, 'missing': missing, 'extra': extra},
        'findings': {
            'confirmed': confirmed,
            'false_negatives': false_negatives,
            'false_positives': false_positives,
            'benign_targets_missing_from_scan': benign_absent,
            'unconsumed_findings': [item['id'] for item in unconsumed],
        },
        'summary': {
            'reference_assets': len(reference['asset-reference']['assets']),
            'matched_assets': len(matched),
            'missing_assets': len(missing),
            'extra_assets': len(extra),
            'expected_findings': len(reference['expected-findings']['expected']),
            'confirmed_findings': len(confirmed),
            'false_negatives': len(false_negatives),
            'benign_checked': len(reference['benign-reference']['benign']),
            'false_positives': len(false_positives),
        },
    }


def span_matches(span, ref):
    """True when a finding evidence (path, line) falls inside a reference guard.

    Guards are 'path' (any line in that file) or 'path:line' (that exact line).
    """
    if ':' in ref:
        ref_path, _, ref_line = ref.rpartition(':')
        if ref_line.isdigit():
            return span[0] == ref_path and str(span[1]) == ref_line
    return span[0] == ref


def write_report(report, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('x', encoding='utf-8') as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
        handle.write('\n')
    return path
