"""Deterministic tools. No LLM is used to compute measurements or outcomes."""
import math
from statistics import fmean
from collections import Counter
from pathlib import Path

from .packages import inspect_package, read_json, safe_path

TOOL_VERSION = 'carla-metrics/v1'


def number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError('invalid_numeric_sample')
    return value


def citation(check: dict, artifact: dict, pointer: str) -> dict:
    return {'manifest_sha256': check['manifest_sha256'],
            'run_id': check['manifest']['run_id'], 'path': artifact['path'],
            'sha256': artifact['sha256'], 'json_pointer': pointer}


def analyze_package(root: Path) -> dict:
    root = Path(root)
    check = inspect_package(root)
    result = {'state': 'insufficient_evidence', 'tool_version': TOOL_VERSION,
              'parameters': {'brake_window_s': [5, 55], 'minimum_initial_speed_mps': 0.2,
                             'alignment': 'command i -> speed i+1'},
              'metrics': {}, 'citations': [], 'gaps': list(check['gaps']) + list(check['errors'])}
    if check['state'] != 'verified':
        return result
    manifest = check['manifest']
    result.update(run_id=manifest['run_id'], manifest_sha256=check['manifest_sha256'],
                  outcome=manifest['execution']['outcome'],
                  error_code=manifest['execution']['error_code'])
    artifacts = [a for a in manifest['artifacts'] if a['role'] == 'result'
                 and a['format'] == 'carla-p1-json/v1']
    if len(artifacts) != 1:
        result['gaps'].append('unsupported_or_ambiguous_raw_format')
        return result
    art = artifacts[0]
    try:
        data = read_json(safe_path(root, art['path']))
        if not isinstance(data, dict):
            raise ValueError('raw_object_required')
        if not isinstance(data.get('status'), str) or not isinstance(data.get('reason'), str):
            raise ValueError('raw_status_reason_required')
        raw_outcome = {'passed': 'succeeded', 'failed': 'failed'}.get(data['status'], 'unknown')
        if data['reason'] == 'EXECUTION_TIMEOUT':
            raw_outcome = 'timed_out'
        if (manifest['execution']['outcome'] != raw_outcome
                or manifest['execution']['error_code'] != data['reason']):
            raise ValueError('producer_outcome_mismatch')
        if data.get('run_id') and data['run_id'] != manifest['run_id']:
            raise ValueError('run_identity_mismatch')
        samples = data['samples']
        if not samples:
            raise ValueError('no_samples')
        frames = [number(s['frame']) for s in samples]
        times = [number(s['sim_time_s']) for s in samples]
        speed = [number(s['state']['speed_mps']) for s in samples]
        error = [number(s['cross_track_error_m']) for s in samples]
        solve = [number(s['solve_s']) for s in samples]
        if any(b <= a for a, b in zip(times, times[1:])):
            raise ValueError('nonmonotonic_time')
        if any(b <= a for a, b in zip(frames, frames[1:])):
            raise ValueError('nonmonotonic_frame')
        for s in samples:
            for name in ('x_m', 'y_m'):
                number(s['state'][name])
            number(s['actuator']['brake'])
            number(s['control']['acceleration_mps2'])
        if any(b-a != 1 for a, b in zip(frames, frames[1:])):
            result['gaps'].append('nonconsecutive_frames; brake pairs excluded')
        n = len(samples)
        window = [times[0], times[-1]]

        def metric(value, unit):
            number(value)
            return {'value': value, 'unit': unit, 'sample_count': n,
                    'window_s': window, 'tool_version': TOOL_VERSION}

        metrics = {
            'cross_track_rms_m': metric(math.hypot(*error)/math.sqrt(n), 'm'),
            'cross_track_max_m': metric(max(abs(x) for x in error), 'm'),
            'solve_max_s': metric(max(solve), 's'),
            'sample_span_s': metric(times[-1]-times[0], 's'),
            'speed_mean_mps': metric(fmean(speed), 'm/s'),
        }
        if all('target_speed_mps' in s.get('diagnostics', {}) for s in samples):
            target = [number(s['diagnostics']['target_speed_mps']) for s in samples]
            metrics['speed_rmse_mps'] = metric(
                math.hypot(*(v-t for v, t in zip(speed, target)))/math.sqrt(n), 'm/s')
        else:
            result['gaps'].append('target_speed_unavailable')
        reference = data.get('reference_world_rear_axle_m')
        final = data.get('final_state')
        if reference and final:
            x, y = map(number, reference[-1])
            metrics['final_position_error_m'] = metric(
                math.hypot(number(final['x_m'])-x, number(final['y_m'])-y), 'm')
        else:
            result['gaps'].append('final_state_or_reference_missing')
        deadline = data.get('effective_control', {}).get('dt')
        if deadline is not None and number(deadline) > 0:
            metrics['solve_deadline_misses'] = metric(sum(x > deadline for x in solve), 'count')
        pairs = []
        alignment = manifest['timing'].get('alignment')
        if (alignment == 'command at i to response at i+1'
                and manifest['timing'].get('clock') == 'simulation'
                and manifest['timing'].get('unit') == 's'):
            for i in range(n-1):
                if (5 <= times[i] <= 55 and samples[i]['actuator']['brake'] > 0
                        and speed[i] > .2 and frames[i+1]-frames[i] == 1):
                    pairs.append((i, samples[i]['control']['acceleration_mps2'],
                                  (speed[i+1]-speed[i])/(times[i+1]-times[i])))
        else:
            result['gaps'].append('alignment_unknown')
        metrics['brake_response'] = {
            'sample_count': len(pairs), 'window_s': [5, 55], 'unit': 'm/s^2',
            'mean_request_mps2': number(fmean(p[1] for p in pairs)) if pairs else None,
            'mean_response_mps2': number(fmean(p[2] for p in pairs)) if pairs else None,
            'next_speed_below_0_05_count': sum(speed[p[0]+1] < .05 for p in pairs),
            'command_sample_indices': [p[0] for p in pairs],
        }
        pointers = ['/samples', '/reason', '/status']
        if final and reference:
            pointers += ['/final_state', '/reference_world_rear_axle_m']
        for i, _, _ in pairs:
            pointers += [f'/samples/{i}/actuator/brake', f'/samples/{i}/control/acceleration_mps2',
                         f'/samples/{i+1}/state/speed_mps']
        result.update(state='analyzed', metrics=metrics,
                      citations=[citation(check, art, p) for p in pointers])
    except (KeyError, AttributeError, TypeError, ValueError, OSError, IndexError, OverflowError) as exc:
        result['gaps'].append({'code': str(exc) if isinstance(exc, ValueError)
                               else 'malformed_raw', 'kind': type(exc).__name__})
    return result


def _flatten(value, prefix=''):
    if isinstance(value, dict) and value:
        for key, child in sorted(value.items()):
            yield from _flatten(child, prefix + '.' + key if prefix else key)
    else:
        yield prefix, value


def compare_packages(roots: list[Path]) -> dict:
    checks, identities, fingerprints = [], {}, set()
    duplicates = 0
    for root in roots:
        check = inspect_package(Path(root))
        if check['state'] != 'verified':
            raise ValueError('unverified_comparison_input')
        manifest = check['manifest']
        identity = (manifest['project_id'], manifest['run_id'])
        h = check['manifest_sha256']
        if identity in identities and identities[identity] != h:
            raise ValueError('identity_conflict')
        identities[identity] = h
        raw_fingerprint = tuple(sorted(a['sha256'] for a in manifest['artifacts']))
        if raw_fingerprint in fingerprints:
            duplicates += 1
            continue
        fingerprints.add(raw_fingerprint)
        checks.append(check)
    conditions = [dict(_flatten({k: c['manifest'][k]
                    for k in ['source', 'environment', 'inputs', 'timing']})) for c in checks]
    keys = sorted(set().union(*(v.keys() for v in conditions))) if conditions else []
    differences, unknowns = [], []
    for key in keys:
        values = [c.get(key) for c in conditions]
        if any(v is None or v == {} or v == 'unknown' for v in values):
            unknowns.append(key)
        if any(v != values[0] for v in values[1:]):
            differences.append({'field': key, 'values': values})
    outcomes = Counter(c['manifest']['execution']['outcome'] for c in checks)
    return {'unique_runs': len(checks), 'duplicates_removed': duplicates,
            'outcomes': dict(outcomes), 'differences': differences, 'unknowns': unknowns,
            'causal_comparison': len(checks) >= 2 and not differences and not unknowns,
            'note': 'condition agreement does not prove causation or independent repeats',
            'runs': [{'run_id': c['manifest']['run_id'],
                      'manifest_sha256': c['manifest_sha256']} for c in checks]}
