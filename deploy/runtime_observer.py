"""Host-only runtime attestation. Never mount Docker's socket in the guard/MCP.

Explicit `approve` captures a trusted deployment baseline. `watch` only observes
and cannot change approvals. Code/dependency bytes come from Docker's filesystem
archive API (`docker cp`), not a component HTTP endpoint or an in-container script.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import hashlib
import http.client
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import time
import threading
import socket
from functools import lru_cache
import urllib.parse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from defender.contracts.versions import canonical_hash, dump_bindings, load_bindings

DEFAULT_PATHS = ('/app', '/usr/local/lib/python3.12', '/usr/local/bin')


class _DockerConnection(http.client.HTTPConnection):
    def __init__(self, path, timeout):
        super().__init__('localhost', timeout=timeout)
        self.path = path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self.path)


@lru_cache(maxsize=8)
def _inspection_socket(host, context):
    # Resolve the same selected endpoint as the CLI, once per host/context.
    if not host or context:
        command = ['docker', 'context', 'inspect'] + ([context] if context else [])
        result = subprocess.run(command + ['--format', '{{.Endpoints.docker.Host}}'],
                                capture_output=True, timeout=10)
        if result.returncode:
            raise RuntimeError('cannot resolve trusted Docker inspection endpoint')
        host = result.stdout.decode().strip()
    endpoint = urllib.parse.urlsplit(host)
    if endpoint.scheme != 'unix':
        return None  # Windows/named-pipe and remote contexts retain the CLI.
    if endpoint.netloc or not endpoint.path.startswith('/'):
        raise ValueError('invalid trusted Docker Unix endpoint')
    return endpoint.path


def docker(*args, timeout=20):
    resource = ('containers' if len(args) == 2 and args[0] == 'inspect' else
                'images' if len(args) == 3 and args[:2] == ('image', 'inspect') else None)
    if resource:
        path = _inspection_socket(os.getenv('DOCKER_HOST', ''), os.getenv('DOCKER_CONTEXT', ''))
        if path:
            connection = _DockerConnection(path, timeout)
            try:
                connection.request('GET', '/' + resource + '/' + urllib.parse.quote(args[-1], safe='') + '/json')
                response = connection.getresponse()
                raw = response.read(4 * 1024 * 1024 + 1)
                if response.status != 200 or len(raw) > 4 * 1024 * 1024:
                    raise RuntimeError('trusted Docker inspection failed: HTTP ' + str(response.status))
                payload = json.loads(raw)
                if not isinstance(payload, dict):
                    raise ValueError('Docker inspection response must be an object')
                return json.dumps([payload]).encode()
            finally:
                connection.close()
    result = subprocess.run(['docker', *args], capture_output=True, timeout=timeout)
    if result.returncode:
        raise RuntimeError(result.stderr.decode(errors='replace')[-500:])
    return result.stdout


def archive_hash(data):
    entries = []
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        for member in archive:
            if '__pycache__' in Path(member.name).parts or member.name.endswith('.pyc'):
                continue
            if member.isfile():
                value = hashlib.sha256(archive.extractfile(member).read()).hexdigest()
            elif member.issym() or member.islnk():
                value = 'link:' + member.linkname
            elif member.isdir():
                continue
            else:
                raise ValueError('unexpected special file in runtime tree')
            entries.append((member.name, member.mode, value))
    return canonical_hash(sorted(entries))


def measure(service, container, paths=DEFAULT_PATHS):
    started = time.time()
    monotonic_started = time.monotonic()
    first = json.loads(docker('inspect', container))[0]
    if not first['State']['Running']:
        raise ValueError('container is not running')
    mounts = [{key: item.get(key) for key in ('Type', 'Source', 'Destination', 'RW', 'Propagation')}
              for item in first.get('Mounts', [])]
    selected = sorted(set(paths) | {item['Destination'] for item in mounts
                                   if not (item['Type'] == 'tmpfs' and item['Destination'] == '/tmp')
                                   and not any(item['Destination'] == path or item['Destination'].startswith(path + '/')
                                              for path in paths)})
    files = {path: archive_hash(docker('cp', container + ':' + path, '-', timeout=60))
             for path in selected}
    last = json.loads(docker('inspect', container))[0]
    if (first['Id'], first['State']['StartedAt'], first['Mounts']) != (
            last['Id'], last['State']['StartedAt'], last['Mounts']):
        raise ValueError('container restarted or mounts changed during host measurement')
    manifest = _runtime_manifest(first, files, mounts)
    return {'service': service, 'status': 'ok', 'measured_at': started,
            'measurement_started_at': started, 'measurement_completed_at': time.time(),
            'measurement_duration_monotonic_seconds': time.monotonic() - monotonic_started,
            'instance_id': first['Id'] + ':' + first['State']['StartedAt'], 'manifest': manifest}




def _runtime_manifest(inspect, files, mounts=None):
    config, host = inspect['Config'], inspect['HostConfig']
    if mounts is None:
        mounts = [{key: item.get(key) for key in ('Type', 'Source', 'Destination', 'RW', 'Propagation')}
                  for item in inspect.get('Mounts', [])]
    image = json.loads(docker('image', 'inspect', inspect['Image']))[0]
    return {'image_id': inspect['Image'], 'image_repo_digests': image.get('RepoDigests', []),
            'files': files, 'mounts': mounts,
            'config_sha256': canonical_hash({key: config.get(key) for key in
                                            ('Entrypoint', 'Cmd', 'Env', 'User', 'WorkingDir')}),
            'isolation': {key: host.get(key) for key in
                          ('ReadonlyRootfs', 'Privileged', 'CapAdd', 'CapDrop', 'SecurityOpt', 'NetworkMode', 'Tmpfs')}}


def _require_immutable(inspect):
    host = inspect['HostConfig']
    if not host.get('ReadonlyRootfs') or host.get('Privileged') or host.get('CapAdd'):
        raise ValueError('immutable runtime requires readonly root without privileged or added capabilities')
    if 'ALL' not in (host.get('CapDrop') or []) or not any(
            str(option) in {'no-new-privileges', 'no-new-privileges:true', 'no-new-privileges=true'} for option in host.get('SecurityOpt') or []):
        raise ValueError('immutable runtime requires dropped capabilities and no-new-privileges')
    # A read-only bind mount is still mutable by its host owner. No bind/volume
    # content is ever covered by an immutable-image shortcut.
    if any(mount.get('Type') != 'tmpfs' or mount.get('Destination') != '/tmp'
           for mount in inspect.get('Mounts', [])):
        raise ValueError('immutable runtime cannot reuse content hashes with host/volume mounts')
    declared_tmpfs = host.get('Tmpfs') or {}
    if any(mount.get('Type') == 'tmpfs' and mount.get('Destination') not in declared_tmpfs
           for mount in inspect.get('Mounts', [])):
        raise ValueError('immutable runtime requires explicit bounded tmpfs options')
    for destination, options in declared_tmpfs.items():
        import re
        option_set = set(str(options).split(','))
        size = next((value for value in option_set if re.fullmatch(r'size=[1-9][0-9]*[kKmMgG]?', value)), None)
        if destination != '/tmp' or not {'noexec', 'nosuid'} <= option_set or size is None:
            raise ValueError('immutable runtime only permits bounded non-executable /tmp tmpfs')


def measure_immutable(service, container, approved_manifest):
    """Fresh inspect proof of a previously fully measured immutable deployment.

    This does not pretend the archive was collected again. Reuse is conditional
    on fresh immutable image ID/config/mount/rootfs constraints on every probe.
    Mutable host or volume mounts, even read-only in the container, fail closed.
    """
    started = time.time()
    monotonic_started = time.monotonic()
    first = json.loads(docker('inspect', container))[0]
    if not first['State']['Running']:
        raise ValueError('container is not running')
    _require_immutable(first)
    if first['Image'] != approved_manifest.get('image_id'):
        raise ValueError('immutable deployment image differs from approval')
    if not approved_manifest.get('files') or approved_manifest.get('isolation', {}).get('ReadonlyRootfs') is not True:
        raise ValueError('immutable deployment has no approved initial full measurement')
    manifest = _runtime_manifest(first, approved_manifest['files'])
    completed = time.time()
    return {'service': service, 'status': 'ok', 'measured_at': started,
            'measurement_started_at': started, 'measurement_completed_at': completed,
            'measurement_duration_monotonic_seconds': time.monotonic() - monotonic_started,
            'measurement_basis': 'fresh_docker_inspect_under_immutable_image_and_readonly_root_invariant',
            'initial_content_hashes_reused_under_invariant': True,
            'instance_id': first['Id'] + ':' + first['State']['StartedAt'], 'manifest': manifest}

def measure_local_process(service, pid, files, *, challenge_directory=None):
    """Linux host reader for isolated local-process integration deployments.

    Explicit files must include every loaded application/dependency file. This
    adapter is for review canaries; Docker deployments use the wider archives.
    /proc evidence is read by this trusted host process, never by the component.
    """
    challenge = read_challenge(challenge_directory, service) if challenge_directory is not None else None
    started = time.time()
    monotonic_started = time.monotonic()
    proc = Path('/proc') / str(int(pid))
    start = (proc / 'stat').read_text().rsplit(')', 1)[1].split()[19]
    values = {}
    for path in files:
        relative = Path(path)
        if not relative.is_absolute():
            raise ValueError('host measurement files must be absolute')
        values[str(relative)] = hashlib.sha256((proc / 'root' / str(relative).lstrip('/')).read_bytes()).hexdigest()
    manifest = {'files': values,
                'executable_sha256': hashlib.sha256((proc / 'exe').read_bytes()).hexdigest(),
                'command_sha256': hashlib.sha256((proc / 'cmdline').read_bytes()).hexdigest(),
                'environment_sha256': hashlib.sha256((proc / 'environ').read_bytes()).hexdigest(),
                'mountinfo_sha256': hashlib.sha256((proc / 'mountinfo').read_bytes()).hexdigest()}
    if start != (proc / 'stat').read_text().rsplit(')', 1)[1].split()[19]:
        raise ValueError('process identity changed during observation')
    result = {'service': service, 'status': 'ok', 'measured_at': started,
            'measurement_started_at': started, 'measurement_completed_at': time.time(),
            'measurement_duration_monotonic_seconds': time.monotonic() - monotonic_started,
            'instance_id': str(pid) + ':' + start, 'manifest': manifest}
    if challenge is not None:
        result['challenge'] = challenge
    return result

def atomic_write(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.tmp')
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, 'w') as stream:
        json.dump(payload, stream, sort_keys=True)
        stream.write('\n')
        stream.flush()
        os.fsync(stream.fileno())
    temporary.replace(path)


def read_challenge(directory, service):
    """Read the guard challenge before starting any fresh host observation."""
    payload = json.loads((Path(directory) / (service + '.json')).read_text())
    if (not isinstance(payload, dict) or payload.get('service') != service
            or not isinstance(payload.get('nonce'), str) or not payload['nonce']
            or not isinstance(payload.get('issuer_id'), str) or not payload['issuer_id']):
        raise ValueError('guard runtime challenge unavailable or malformed')
    return payload


def observe_one(service, container, output, paths=DEFAULT_PATHS, approved_manifest=None, challenges=None):
    try:
        challenge = read_challenge(challenges, service) if challenges is not None else None
        result = (measure_immutable(service, container, approved_manifest) if approved_manifest is not None
                  else measure(service, container, paths))
        if challenge is not None:
            result['challenge'] = challenge
    except Exception as exc:
        result = {'service': service, 'status': 'error', 'measured_at': time.time(),
                  'error': str(exc)}
    atomic_write(output / (service + '.json'), result)
    return result


def watch_one(service, container, output, *, paths=DEFAULT_PATHS, approved_manifest=None,
              challenges=None, interval=.5, stop=None):
    """Independent worker: a slow service cannot delay another service's refresh."""
    stop = stop if stop is not None else threading.Event()
    while not stop.is_set():
        started = time.monotonic()
        observe_one(service, container, output, paths, approved_manifest, challenges)
        stop.wait(max(.01, interval - (time.monotonic() - started)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=('approve', 'watch', 'once'))
    parser.add_argument('--containers', type=Path, required=True,
                        help='trusted JSON object mapping service names to container IDs')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--bindings', type=Path)
    parser.add_argument('--challenges', type=Path, help='guard-owned challenges, host read-only; required for watch')
    parser.add_argument('--approved-bindings', type=Path)
    parser.add_argument('--interval', type=float, default=0.5)
    args = parser.parse_args()
    if args.mode == 'watch' and args.challenges is None:
        parser.error('watch requires guard-owned --challenges; no wall-clock freshness fallback')
    containers = json.loads(args.containers.read_text())
    if args.mode == 'approve' and (not args.bindings or not args.approved_bindings):
        parser.error('approve needs --bindings and --approved-bindings; originals are never overwritten')
    if args.mode == 'approve' and args.bindings.resolve() == args.approved_bindings.resolve():
        parser.error('approval must use a new binding file')
    approved = load_bindings(args.bindings) if args.mode == 'watch' and args.bindings else {}
    if args.mode == 'watch':
        stop = threading.Event()
        with ThreadPoolExecutor(max_workers=max(1, len(containers))) as pool:
            futures = [pool.submit(watch_one, service, container, args.output,
                                   approved_manifest=approved[service].runtime_manifest if service in approved else None,
                                   challenges=args.challenges, interval=args.interval, stop=stop)
                       for service, container in containers.items()]
            try:
                for future in futures:
                    future.result()
            finally:
                stop.set()
        return 0
    while True:
        with ThreadPoolExecutor(max_workers=max(1, len(containers))) as pool:
            futures = {service: pool.submit(observe_one, service, container, args.output, DEFAULT_PATHS,
                                                       approved[service].runtime_manifest if service in approved else None, args.challenges)
                       for service, container in containers.items()}
            results = {service: future.result() for service, future in futures.items()}
        if args.mode == 'approve':
            if any(result['status'] != 'ok' for result in results.values()):
                raise RuntimeError('cannot approve unavailable runtime')
            bindings = load_bindings(args.bindings)
            for service, result in results.items():
                bindings[service] = replace(bindings[service], runtime_manifest=result['manifest'])
            atomic_write(args.approved_bindings, dump_bindings(bindings))
        if args.mode != 'watch':
            return 0 if all(item['status'] == 'ok' for item in results.values()) else 1
        time.sleep(max(0.05, args.interval))


if __name__ == '__main__':
    raise SystemExit(main())
