"""JSON-first command line for explicit local evidence packages."""
import argparse
import json
import os
import sys
from pathlib import Path

from .analysis import compare_packages
from .contracts import Manifest
from .legacy import adapt_history
from .packages import import_package
from .workflow import Service


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError('invalid_arguments')


def main(argv=None):
    # This offline product never enables remote telemetry inherited from the shell.
    os.environ['LANGCHAIN_TRACING_V2'] = 'false'
    os.environ['LANGSMITH_TRACING'] = 'false'
    parser = Parser(description='EvidenceLab offline diagnosis baseline')
    parser.add_argument('--workspace', type=Path, default=Path('artifacts/workspace'))
    commands = parser.add_subparsers(dest='command', required=True)
    imp = commands.add_parser('import')
    imp.add_argument('package', type=Path)
    cmp = commands.add_parser('compare')
    cmp.add_argument('packages', nargs='+', type=Path)
    diag = commands.add_parser('diagnose')
    diag.add_argument('packages', nargs='+', type=Path)
    diag.add_argument('--question', required=True)
    diag.add_argument('--max-steps', type=int, default=10)
    diag.add_argument('--wall-seconds', type=float, default=120)
    diag.add_argument('--queue', action='store_true')
    for name in ['status', 'cancel', 'report', 'resume']:
        sub = commands.add_parser(name)
        sub.add_argument('task_id')
        if name == 'resume':
            sub.add_argument('--max-steps', type=int)
            sub.add_argument('--wall-seconds', type=float)
            sub.add_argument('--packages', nargs='+', type=Path)
    adapter = commands.add_parser('adapt-history')
    adapter.add_argument('root', type=Path)
    adapter.add_argument('--output', required=True, type=Path)
    commands.add_parser('schema')
    try:
        args = parser.parse_args(argv)
        if args.command == 'schema':
            result = Manifest.model_json_schema()
        elif args.command == 'adapt-history':
            result = adapt_history(args.root, args.output)
        elif args.command == 'import':
            result = import_package(args.package, args.workspace)
        elif args.command == 'compare':
            result = compare_packages(args.packages)
        else:
            service = Service(args.workspace)
            if args.command == 'diagnose':
                result = service.create(args.packages, args.question, args.max_steps,
                                        args.wall_seconds)
                if not args.queue:
                    result = service.run(result['task_id'])
            elif args.command == 'resume':
                result = service.resume(args.task_id, args.max_steps, args.wall_seconds,
                                        args.packages)
            else:
                result = getattr(service, args.command)(args.task_id)
        # Events contain complete tool outputs; status stays compact on stdout.
        if 'events' in result:
            result = {**result, 'events': [e['node'] for e in result['events']]}
        print(json.dumps(result, ensure_ascii=False, allow_nan=False))
        return 2 if result.get('state') in {'waiting_input', 'budget_exhausted', 'cancelled',
                    'insufficient_evidence', 'failed'} else 0
    except (ValueError, OSError, TypeError) as exc:
        code = str(exc).split(':')[0] if isinstance(exc, ValueError) else type(exc).__name__
        print(json.dumps({'error': {'code': code}}, ensure_ascii=False))
        return 1


if __name__ == '__main__':
    sys.exit(main())
