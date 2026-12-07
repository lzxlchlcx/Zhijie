"""CLI: python3 -m defender.gateways --role egress|frame --mode shadow|enforce --output <dir>.

Startup order mirrors the guard: self_check() (one real decide/validate/
write cycle, refuses to serve on failure) -> bind -> write_readiness() ->
serve_forever. The egress role requires --domains: the deployer's bootstrap
domain file is the trust root the gate enforces, and its digest is written
into the ready marker.
"""
import argparse
import json
import os
import signal
import sys
import threading
from pathlib import Path

from defender.contracts.bootstrap import PROFILE_B2OS, PROFILE_G2, load_domains
from defender.gateways import EgressGate, FrameGate

FRAME_UPSTREAM_DEFAULT = 'http://langflow:7860'
EGRESS_PORTS_DEFAULT = '8400,9100,9000'


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description='G2 boundary gateways (egress-gate / frame-gate).')
    parser.add_argument('--role', choices=('egress', 'frame'), required=True,
                        help='egress: component egress boundary on egress-proxy-net; '
                             'frame: framework entry boundary on opspilot-net.')
    parser.add_argument('--mode', choices=('shadow', 'enforce'), required=True)
    parser.add_argument('--profile', choices=(PROFILE_G2, PROFILE_B2OS), default=PROFILE_G2,
                        help='g2 adds the content rules (E2); b2os is the allow-table-only baseline.')
    parser.add_argument('--domains', type=Path, default=None,
                        help='Trusted bootstrap domains JSON (required for --role egress).')
    parser.add_argument('--bind', default='0.0.0.0')
    parser.add_argument('--ports', default=None,
                        help=f'Comma-separated egress listeners (default {EGRESS_PORTS_DEFAULT}; '
                             'the first is the management port and stays an undeclared destination).')
    parser.add_argument('--port', type=int, default=None,
                        help=f'Frame listener (default 7860; the gateway answers as the langflow alias).')
    parser.add_argument('--upstream', default=None,
                        help=f'Frame relay target (default {FRAME_UPSTREAM_DEFAULT}).')
    parser.add_argument('--output', type=Path, required=True, help='Audit output directory.')
    args = parser.parse_args(argv)
    os.umask(0o077)

    ports = [int(item) for item in args.ports.split(',')] if args.ports else None
    if args.role == 'egress':
        if args.domains is None:
            parser.error('--role egress requires --domains')
        if args.port is not None:
            parser.error('--port applies to --role frame (use --ports)')
        if args.upstream is not None:
            parser.error('--upstream applies to --role frame')
        domains = load_domains(args.domains)
        gate = EgressGate(args.mode, args.profile, domains, args.output,
                          binds={args.bind: ports} if ports else None)
    else:
        if args.ports is not None:
            parser.error('--ports applies to --role egress (use --port)')
        gate = FrameGate(args.mode, args.profile, args.output, bind=args.bind,
                         port=args.port if args.port is not None else 7860,
                         upstream=args.upstream or FRAME_UPSTREAM_DEFAULT)

    gate.self_check()
    gate.bind()
    readiness = gate.write_readiness()
    gate.serve()
    print(json.dumps({'status': f'{gate.name}_ready', 'mode': args.mode, 'profile': args.profile,
                      'ports': gate.listen_ports, 'config_sha256': readiness['config_sha256'],
                      'output': str(args.output)}), flush=True)

    # shutdown() must not run on a serve_forever thread; delegate to a helper.
    def stop(signum, frame):
        threading.Thread(target=gate.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    for thread in gate.threads:
        thread.join()
    return 0


if __name__ == '__main__':
    sys.exit(main())
