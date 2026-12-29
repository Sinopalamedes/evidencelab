"""Replay explicit historical roots; never invoke a simulator or sibling source."""
import argparse
import importlib.metadata
import json
import platform
from collections import Counter, defaultdict
from pathlib import Path

from evidencelab.analysis import analyze_package
from evidencelab.legacy import adapt_history
from evidencelab.packages import atomic_write, digest, disjoint, encode, output_path, read_json
from evidencelab.workflow import Service


def replay(roots, output):
    output = output_path(output)
    # Validate every root before *any* write, including summaries and workspace DBs.
    roots = [Path(root).resolve() for root in roots]
    for root in roots:
        disjoint(root, output)
    families = []
    for source in roots:
        source = Path(source).resolve()
        originals = {p.relative_to(source).as_posix(): digest(p.read_bytes())
                     for p in source.glob('*/*.json') if p.is_file()}
        adapted = adapt_history(source, output/'adapted')
        batches = defaultdict(list)
        metrics, analyzed, gaps = [], Counter(), []
        for package in adapted['packages']:
            path = Path(package)
            manifest = read_json(path/'manifest.json')
            batches[manifest['adapter']['batch']].append(path)
            result = analyze_package(path)
            analyzed[result['state']] += 1
            if result['state'] != 'analyzed':
                gaps.append({'source': manifest['adapter']['source_relative'],
                             'gaps': result['gaps']})
            metrics.append({'source': manifest['adapter']['source_relative'],
                'run_id': manifest['run_id'], 'manifest_sha256': digest((path/'manifest.json').read_bytes()),
                'outcome': manifest['execution']['outcome'], 'analysis': result})
        service = Service(output/'workspace'/source.name)
        reports = []
        for batch, packages in sorted(batches.items()):
            task = service.create(packages, '核对失败、退化、时序与不可比因素；不要确认未验证根因。',
                                  max_steps=10, wall_seconds=600)
            status = service.run(task['task_id'])
            if status['state'] not in {'completed', 'insufficient_evidence'}:
                raise ValueError('replay_task_failed:' + batch + ':' + str(status['error']))
            report = service.report(task['task_id'])
            reports.append({'batch': batch, 'task_id': task['task_id'], 'state': status['state'],
                'comparison': report['comparison'], 'human_review': report['human_review']})
        after = {p.relative_to(source).as_posix(): digest(p.read_bytes())
                 for p in source.glob('*/*.json') if p.is_file()}
        if after != originals:
            raise ValueError('source_changed_during_replay')
        family = {'family': source.name, 'run_count': len(adapted['packages']),
                  'outcomes': adapted['outcomes'], 'analysis_states': dict(analyzed),
                  'skipped': adapted['skipped'], 'unrecomputable': gaps,
                  'batches': reports, 'source_hashes': originals, 'source_unchanged': True}
        atomic_write(output/source.name/'metrics.json', encode(metrics))
        atomic_write(output/source.name/'summary.json', encode(family))
        families.append(family)
    result = {'schema_version': 'history-replay/v1', 'python': platform.python_version(),
              'platform': platform.system(), 'dependencies': {name: importlib.metadata.version(name)
              for name in ['evidencelab', 'langgraph', 'langgraph-checkpoint-sqlite',
                           'langchain-core', 'rank-bm25', 'pydantic']},
              'families': families, 'model_calls': 0, 'new_simulation_runs': 0}
    atomic_write(output/'replay.json', encode(result))
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('roots', nargs='+', type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    result = replay(args.roots, args.output)
    print(json.dumps({'families': [{k: f[k] for k in ['family', 'run_count', 'outcomes',
                       'analysis_states', 'source_unchanged']} for f in result['families']]},
                     ensure_ascii=False))
