"""CLI: python3 -m defender.guard --port 8300 --mode shadow|enforce --output <dir>.

Optional --bindings <path> loads the deploy-side implementation bindings
(defender.contracts.versions); loading failures are fatal. With bindings the
guard checks fresh host measurements and bounded public-interface probes.
"""
import argparse
import hashlib
import json
import os
import signal
import sys
import threading
from pathlib import Path

from defender.contracts.versions import load_bindings
from defender.guard import DEFAULT_ROUTES, GuardServer


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description='In-line MCP tool guard (G1-T04).')
    parser.add_argument('--bind', default='127.0.0.1', help='Listen address (container entry uses 0.0.0.0).')
    parser.add_argument('--port', type=int, default=8300)
    parser.add_argument('--mode', choices=('shadow', 'enforce'), required=True)
    parser.add_argument('--output', type=Path, required=True, help='Audit output directory.')
    parser.add_argument('--routes', type=Path, default=None,
                        help='Optional JSON file mapping service name to upstream MCP URL; defaults to mcp-<service>:8000.')
    parser.add_argument('--bindings', type=Path, default=None,
                        help='Optional deploy-side implementation-bindings JSON; requires trusted runtime measurement and interface verification.')
    parser.add_argument('--audit-queue', type=int, default=0, metavar='N',
                        help='Enable the bounded audit pipeline with queue size N (0 keeps the fully synchronous path).')
    parser.add_argument('--runtime-measurements', type=Path, default=None, help='Trusted host-side runtime measurement directory.')
    parser.add_argument('--runtime-challenges', type=Path, default=None,
                        help='Guard-writable challenge directory, read by the trusted host observer only.')
    args = parser.parse_args(argv)
    os.umask(0o077)

    routes = dict(DEFAULT_ROUTES)
    if args.routes:
        overrides = json.loads(args.routes.read_text(encoding='utf-8'))
        unknown = set(overrides) - set(routes)
        if unknown:
            parser.error(f'unknown services in routes file: {sorted(unknown)}')
        routes.update(overrides)

    bindings, bindings_sha256 = None, None
    if args.bindings:
        try:
            bindings = load_bindings(args.bindings)
            bindings_sha256 = hashlib.sha256(args.bindings.read_bytes()).hexdigest()
        except (OSError, ValueError) as exc:
            parser.error(f'cannot load bindings {args.bindings}: {exc}')

    secret_file = os.environ.get('GUARD_DELEGATION_SECRET_FILE')
    delegation_secret = Path(secret_file).read_bytes().strip() if secret_file else os.environ.get('GUARD_DELEGATION_SECRET')
    guard = GuardServer(args.mode, args.output, bind=args.bind, port=args.port, routes=routes,
                        bindings=bindings, bindings_sha256=bindings_sha256,
                        audit_queue_size=args.audit_queue or None, delegation_secret=delegation_secret,
                        runtime_measurements=args.runtime_measurements, runtime_challenges=args.runtime_challenges)
    guard.self_check()
    guard.start()
    readiness = guard.write_readiness()
    print(json.dumps({'status': 'guard_ready' if readiness['ready'] else 'guard_started_not_ready',
                      'ready': readiness['ready'], 'mode': args.mode, 'port': guard.server.server_address[1],
                      'output': str(args.output)}), flush=True)

    # shutdown() must not run on the serve_forever thread; delegate to a
    # helper. The helper must be non-daemon AND joined before main returns:
    # it drains the audit queue and writes audit-queue-stats.json, and a
    # daemon thread would be killed mid-drain when the interpreter exits.
    stopper = threading.Thread(target=guard.shutdown, daemon=False)

    def stop(signum, frame):
        stopper.start()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    guard.thread.join()
    if stopper.is_alive() or threading.current_thread() is not stopper:
        stopper.join(timeout=30)
    return 0


if __name__ == '__main__':
    sys.exit(main())
