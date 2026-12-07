"""CLI: python3 -m defender.assets --source <AgentRange dir> --output <output dir>."""
import argparse
import json
import sys
from pathlib import Path

from .scanner import run


def main(argv=None):
    parser = argparse.ArgumentParser(prog='defender.assets', description=__doc__)
    parser.add_argument('--source', required=True, help='AgentRange tree to inventory (read-only)')
    parser.add_argument('--output', required=True, help='directory for assets.json / findings.jsonl')
    args = parser.parse_args(argv)
    try:
        summary = run(Path(args.source), Path(args.output))
    except ValueError as exc:
        print(f'error: {exc}', file=sys.stderr)
        return 2
    print(json.dumps(summary, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
