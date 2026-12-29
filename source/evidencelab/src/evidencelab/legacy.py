"""Explicit, read-only adapter for the two reviewed CARLA historical families."""
from collections import Counter
from pathlib import Path

from .packages import (atomic_write, digest, disjoint, encode, inspect_package,
                       output_path, read_json, safe_path)

FAMILIES = {'carla-validation-20261108', 'carla-terminal-20261109'}


def adapt_history(root: Path, output: Path) -> dict:
    root, output = Path(root).resolve(), output_path(output)
    if root.name not in FAMILIES:
        raise ValueError('unsupported_history')
    disjoint(root, output)
    packages, skipped, outcomes, seen = [], [], Counter(), {}
    for candidate in sorted(root.glob('*/*.json')):
        relative = candidate.relative_to(root).as_posix()
        try:
            path = safe_path(root, relative)
            raw_bytes = path.read_bytes()
            data = read_json(path)
        except (OSError, ValueError):
            skipped.append({'path': relative, 'reason': 'unreadable_json'})
            continue
        if not isinstance(data, dict) or not isinstance(data.get('samples'), list):
            continue
        if 'status' not in data or 'reason' not in data:
            skipped.append({'path': relative, 'reason': 'missing_status'})
            continue
        raw_hash = digest(raw_bytes)
        run_id = data.get('run_id') or 'legacy-' + raw_hash
        if run_id in seen:
            if seen[run_id] != raw_hash:
                raise ValueError('identity_conflict')
            continue
        seen[run_id] = raw_hash
        profile = data.get('profile', {})
        outcome = {'passed': 'succeeded', 'failed': 'failed'}.get(data['status'], 'unknown')
        if data['reason'] == 'EXECUTION_TIMEOUT':
            outcome = 'timed_out'
        missing = ['UTC start/end unavailable', 'seed/repetition independence unverified',
                   'historical command/exit code unavailable', 'dropped sample count unknown',
                   'Git revision/dirty unknown']
        if not data.get('run_id'):
            missing.append('original run_id unavailable; content-derived identity')
        if not data.get('source_sha256'):
            missing.append('source snapshot unavailable')
        if data.get('observation_errors'):
            missing.append('producer observation errors present')
        config_hash = digest(encode(profile))
        manifest = {
            'schema_version': 'experiment-evidence/v1', 'record_kind': 'historical_adaptation',
            'project_id': '02-autoware-carla-mpc', 'run_id': run_id,
            'experiment_id': root.name, 'parent_run_id': None,
            'source': {'revision': None, 'dirty': None,
                       'snapshot_manifest': data.get('source_sha256'),
                       'unknown_reason': 'historical raw preserves file hashes only'},
            'environment': {k: data.get(k) for k in ['python_version', 'host_platform',
                            'client_version', 'server_version']},
            'inputs': {'scenario_id': candidate.stem.rsplit('-', 1)[0],
                       'map': data.get('map') or profile.get('map'),
                       'map_sha256': data.get('map_opendrive_sha256'),
                       'model': profile.get('vehicle'),
                       'controller': data.get('controller') or profile.get('controller'),
                       'effective_config': profile, 'config_sha256': config_hash,
                       'producer_profile_sha256': data.get('profile_sha256'),
                       'reference_sha256': data.get('reference_sha256'),
                       'initial_state': data.get('measured_start_state'),
                       'seed': None, 'threshold_version': 'carla-evaluation-v1'},
            'timing': {'clock': 'simulation', 'unit': 's',
                       'started_at_utc': None, 'ended_at_utc': None,
                       'alignment': 'command at i to response at i+1'},
            'execution': {'command_redacted': None, 'exit_code': None,
                          'outcome': outcome, 'error_code': data['reason']},
            'artifacts': [{'role': 'result', 'path': 'raw.json', 'sha256': raw_hash,
                           'size_bytes': len(raw_bytes), 'locator_kind': 'json_pointer',
                           'format': 'carla-p1-json/v1'}],
            'integrity': {'state': 'partial', 'missing': missing, 'dropped_samples': None},
            'metrics': [],
            'lifecycle': {'stop_verified': data.get('stop_verified'),
                          'cleanup_verified': (not data['cleanup_errors'])
                          if isinstance(data.get('cleanup_errors'), list) else None},
            'adapter': {'version': 'carla-history/v1', 'source_relative': relative,
                        'source_sha256': raw_hash, 'batch': candidate.parent.name,
                        'cohort': 'probe' if 'probe' in candidate.parent.name else 'matrix'},
        }
        destination = output_path(output / root.name / digest(encode([run_id, raw_hash])))
        manifest_bytes = encode(manifest)
        if destination.exists():
            check = inspect_package(destination)
            if (check['state'] != 'verified'
                    or check['manifest_sha256'] != digest(manifest_bytes)):
                raise ValueError('existing_adaptation_conflict')
        else:
            destination.mkdir(parents=True)
            atomic_write(destination / 'raw.json', raw_bytes)
            atomic_write(destination / 'manifest.json', manifest_bytes)
        packages.append(str(destination))
        outcomes[outcome] += 1
    result = {'adapter': 'carla-history/v1', 'family': root.name, 'packages': packages,
              'outcomes': dict(outcomes), 'skipped': skipped, 'source_read_only': True}
    atomic_write(output / root.name / 'adaptation.json', encode(result))
    return result
