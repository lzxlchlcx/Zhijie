"""Compare three versions of the guard over signed, verified loopback HTTP reads."""
import argparse
from collections import Counter
import hashlib
import http.client
import io
import json
import math
import os
import platform
import secrets
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = Path(__file__).resolve()
BASE = 'df0cbe218f27f5d4bd2b59e9ed78845b798578cc'
SEED = 'results/priority-fixes-20261021/guard-a3/guard/resource-labels.json'
TOOLS = {'tools': [{'name': 'search', 'description': 'Look up a weekly report', 'inputSchema': {'type': 'object'}}]}
WARMUP = 8


class Knowledge(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if data['method'] == 'tools/list':
            result = TOOLS
        elif data['method'] == 'tools/call' and data['params']['name'] == 'search':
            result = {'title': data['params']['arguments']['q']}
        else:
            self.send_error(400)
            return
        body = json.dumps({'jsonrpc': '2.0', 'id': data['id'], 'result': result}).encode()
        self.send_response(200)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def percentiles(samples):
    ordered = sorted(samples)
    return {f'p{p}_ms': round(ordered[math.ceil(len(ordered) * p / 100) - 1], 3) for p in (50, 95, 99, 100)}


def audit_counts(directory, count):
    def rows(name):
        with (directory / name).open() as stream:
            return [json.loads(line) for line in stream]
    decisions = rows('decisions.jsonl')
    enforcements = rows('enforcements.jsonl')
    observations = rows('tool-observations.jsonl')
    events = rows('events.jsonl')
    calls = [e for e in events if e['event_type'] == 'tool_call']
    results = [e for e in events if e['event_type'] == 'tool_result']
    identifiers = {r['call_id'] for r in decisions}
    assert all(len(group) == count for group in (decisions, enforcements, observations, calls, results))
    assert len(events) == 2 * count and len(identifiers) == count and all(d['action'] == 'allow' for d in decisions)
    assert all(e['details']['binding_status'] == 'verified' for e in calls)
    for group in (enforcements, observations, [e['details'] for e in calls], [e['details'] for e in results]):
        assert {r['call_id'] for r in group} == identifiers
    return {'allowed': len(decisions), 'verified': len(calls), 'correlated_calls': len(identifiers),
            'audit_rows': len(decisions) + len(enforcements) + len(observations) + len(events)}


def cell(source, seed, concurrency, requests):
    sys.path.insert(0, str(source))
    from defender.contracts.versions import BINDING_VERSION, ImplementationBinding, interface_fingerprint
    from defender.guard import GuardServer
    from defender.identity import HEADER_DELEGATION, arguments_digest, canonical_bytes, issue_delegation
    from deploy.runtime_observer import atomic_write, measure_local_process

    with tempfile.TemporaryDirectory(prefix='zhijie-http-') as tmp:
        directory = Path(tmp)
        shutil.copyfile(seed, directory / 'resource-labels.json')
        upstream = ThreadingHTTPServer(('127.0.0.1', 0), Knowledge)
        thread = threading.Thread(target=upstream.serve_forever, kwargs={'poll_interval': .05})
        thread.start()
        key = secrets.token_bytes(32)
        measurements = directory / 'host'
        stop = threading.Event()
        host_errors = []
        guard = observer = None
        try:
            manifest = measure_local_process('knowledge', os.getpid(), [SCRIPT])['manifest']
            surface = interface_fingerprint(TOOLS)
            binding = ImplementationBinding('knowledge', 'sha256:' + hashlib.sha256(SCRIPT.read_bytes()).hexdigest(),
                                           surface, BINDING_VERSION, 'benchmark operator', (SCRIPT.name,), surface, manifest)
            guard = GuardServer('enforce', directory, bind='127.0.0.1', port=0, delegation_secret=key,
                                routes={'knowledge': f'http://127.0.0.1:{upstream.server_port}/mcp'},
                                bindings={'knowledge': binding}, runtime_measurements=measurements).start()

            def publish():
                evidence = measure_local_process('knowledge', os.getpid(), [SCRIPT],
                                                 challenge_directory=guard.runtime_challenges.directory)
                atomic_write(measurements / 'knowledge.json', evidence)

            def refresh():
                try:
                    while not stop.wait(.25):
                        publish()
                except Exception as error:
                    host_errors.append(repr(error))

            publish()
            observer = threading.Thread(target=refresh)
            observer.start()

            def fetch(i):
                start = time.perf_counter_ns()
                arguments = {'q': f'weekly report {i % 16:02d}'}
                token = issue_delegation(key, subject='reader', role='support-agent', scope={}, session_id='weekly',
                                         trace_id=f'request-{i}', service='knowledge', tool='search', arguments=arguments,
                                         capabilities=['knowledge.search'], purpose='read weekly report')
                body = json.dumps({'jsonrpc': '2.0', 'id': i, 'method': 'tools/call',
                                   'params': {'name': 'search', 'arguments': arguments}})
                conn = http.client.HTTPConnection('127.0.0.1', guard.server.server_port, timeout=15)
                try:
                    conn.request('POST', '/knowledge', body, {'Content-Type': 'application/json', HEADER_DELEGATION: token})
                    response = conn.getresponse()
                    reply = json.loads(response.read())
                    assert response.status == 200 and reply == {'jsonrpc': '2.0', 'id': i, 'result': {'title': arguments['q']}}
                finally:
                    conn.close()
                return round((time.perf_counter_ns() - start) / 1e6, 4)

            with ThreadPoolExecutor(max_workers=concurrency) as clients:
                list(clients.map(fetch, range(-WARMUP, 0)))
                start = time.perf_counter()
                samples = list(clients.map(fetch, range(requests)))
                elapsed = time.perf_counter() - start
        finally:
            stop.set()
            if observer is not None:
                observer.join()
            if guard is not None:
                guard.shutdown()
            upstream.shutdown()
            thread.join()
            upstream.server_close()
        assert not host_errors, host_errors
        expected = Counter()
        for i in range(-WARMUP, requests):
            title = f'weekly report {i % 16:02d}'
            digest = hashlib.sha256(canonical_bytes({'title': title})).hexdigest()
            resource = 'knowledge:search:' + arguments_digest({'q': title}) + '@sha256:' + digest
            expected[resource] += 1
        database = directory / 'resource-labels.sqlite3'
        if database.exists():
            with sqlite3.connect(f'{database.as_uri()}?mode=ro', uri=True) as conn:
                versions = dict(conn.execute('SELECT resource_key, version FROM labels'))
        else:
            recorded = json.loads((directory / 'resource-labels.json').read_bytes())['labels']
            versions = {key: row['version'] for key, row in recorded.items()}
        assert all(versions.get(key) == version for key, version in expected.items())
        return {'latency_ms': samples, 'elapsed_seconds': elapsed, 'label_updates_verified': sum(expected.values()),
                'audits': audit_counts(directory, WARMUP + requests)}


def run(args):
    def git(*argv):
        return subprocess.check_output(['git', *argv], cwd=ROOT)
    seed_bytes = git('show', f'{BASE}:{SEED}')
    original = json.loads(seed_bytes)['labels']
    output = {'baseline_commit': BASE, 'seed_sha256': hashlib.sha256(seed_bytes).hexdigest(),
              'script_sha256': hashlib.sha256(SCRIPT.read_bytes()).hexdigest(), 'python': sys.version,
              'system': platform.platform(), 'sqlite': sqlite3.sqlite_version, 'logical_cpus': os.cpu_count(),
              'warmup_per_run': WARMUP, 'results': []}
    with tempfile.TemporaryDirectory(prefix='zhijie-variants-') as tmp:
        base = Path(tmp) / 'baseline'
        base.mkdir()
        archive = git('archive', BASE, '--', 'defender', 'deploy/runtime_observer.py')
        with tarfile.open(fileobj=io.BytesIO(archive)) as files:
            files.extractall(base, filter='data')
        partial = Path(tmp) / 'labels_only'
        shutil.copytree(base, partial)
        labels = Path('defender/provenance/labels.py')
        shutil.copyfile(ROOT / labels, partial / labels)
        sources = {'baseline': base, 'labels_only': partial, 'optimized': ROOT}
        output['source_sha256'] = {
            name: {str(p): hashlib.sha256((src / p).read_bytes()).hexdigest() for p in
                   (labels, Path('defender/guard/__init__.py'), Path('defender/audit/queue.py'))}
            for name, src in sources.items()}
        for size in args.sizes:
            assert size >= 1
            seed = Path(tmp) / f'seed-{size}.json'
            items = list(original.items())
            expanded = {}
            for i in range(size):
                key, row = items[i % len(items)]
                if i >= len(items):
                    key = f'copy-{i // len(items)}:' + key
                expanded[key] = {**row, 'resource_key': key}
            if size == len(items):
                seed.write_bytes(seed_bytes)
            else:
                seed.write_text(json.dumps({'schema_version': 'g3-labels-v1', 'labels': expanded}, indent=2) + '\n')
            for concurrency in args.concurrency:
                for rep in range(args.rounds):
                    names = list(sources)
                    for name in names[rep % 3:] + names[:rep % 3]:
                        raw = subprocess.check_output([sys.executable, '-B', str(SCRIPT), '--cell', str(sources[name]),
                                                       str(seed), str(concurrency), str(args.requests)])
                        row = dict(json.loads(raw), version=name, labels=size, concurrency=concurrency, repetition=rep + 1)
                        output['results'].append(row)
                        print(name, size, concurrency, rep + 1, percentiles(row['latency_ms']), flush=True)
    output['summary'] = []
    for size in args.sizes:
        for concurrency in args.concurrency:
            for name in ('baseline', 'labels_only', 'optimized'):
                group = [r for r in output['results'] if (r['labels'], r['concurrency'], r['version']) ==
                         (size, concurrency, name)]
                samples = [value for r in group for value in r['latency_ms']]
                elapsed = sum(r['elapsed_seconds'] for r in group)
                output['summary'].append(dict(version=name, labels=size, concurrency=concurrency,
                                               requests=len(samples), requests_per_second=round(len(samples)/elapsed, 2),
                                               **percentiles(samples)))
    args.output.write_text(json.dumps(output, ensure_ascii=False, indent=2) + '\n')


if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] == '--cell':
        print(json.dumps(cell(Path(sys.argv[2]), Path(sys.argv[3]), int(sys.argv[4]), int(sys.argv[5]))))
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument('--output', type=Path, required=True)
        parser.add_argument('--sizes', type=int, nargs='+', default=[1503, 10000])
        parser.add_argument('--concurrency', type=int, nargs='+', default=[1, 4])
        parser.add_argument('--requests', type=int, default=100)
        parser.add_argument('--rounds', type=int, default=3)
        options = parser.parse_args()
        if options.output.exists() or min(*options.sizes, *options.concurrency, options.requests, options.rounds) < 1:
            parser.error('choose a new output path and positive test dimensions')
        run(options)
