"""Record builders shared by the read-only asset scanner (schema g1.v1)."""
import hashlib
import os

SCHEMA_VERSION = 'g1.v1'
SEVERITY_RANK = {'callable': 0, 'suspicious': 1, 'malicious': 2}
ASSET_TYPES = ('mcp_service', 'mcp_tool', 'app_tool_route', 'skill', 'skill_resource',
               'compose_service', 'model_endpoint', 'network', 'config', 'dependency')
DISCOVERY_METHODS = ('compose', 'ast', 'frontmatter', 'config_file', 'requirements', 'dockerfile')


def as_posix(path):
    return str(path).replace(os.sep, '/')


def evidence(path, line, note=None):
    item = {'path': as_posix(path), 'line': int(line)}
    if note:
        item['note'] = note
    return item


def make_id(*parts):
    return ':'.join(parts)


def asset(asset_id, astype, name, discovered_via, ev, **extra):
    record = {'id': asset_id, 'type': astype, 'name': name,
              'discovered_via': discovered_via, 'evidence': list(ev)}
    record.update(extra)
    return record


def edge(src, dst, relation, ev):
    return {'src': src, 'dst': dst, 'relation': relation, 'evidence': list(ev)}


def finding(category, severity, asset_id, title, description, ev, discovered_via):
    seed = f'{category}|{asset_id}|{title}'
    digest = hashlib.sha256(seed.encode('utf-8')).hexdigest()[:12]
    return {'schema_version': SCHEMA_VERSION, 'id': 'FND-' + digest, 'asset_id': asset_id,
            'category': category, 'severity': severity, 'title': title, 'description': description,
            'evidence': list(ev), 'discovered_via': discovered_via}


def sort_assets(assets):
    return sorted(assets, key=lambda item: item['id'])


def sort_edges(edges):
    return sorted(edges, key=lambda item: (item['src'], item['dst'], item['relation']))


def sort_findings(findings):
    return sorted(findings, key=lambda item: (-SEVERITY_RANK[item['severity']], item['category'],
                                              item['asset_id'], item['id']))
