"""Fixed historical regression checks; these are engineering checks, not human gold labels."""
import argparse
import json
import math
from pathlib import Path

from evidencelab.packages import atomic_write, encode, read_json


def verify(output: Path) -> dict:
    output = Path(output)
    replay = read_json(output/'replay.json')
    families = {f['family']: f for f in replay['families']}
    checks = []

    def check(name, actual, expected):
        passed = actual == expected
        checks.append({'name': name, 'actual': actual, 'expected': expected, 'passed': passed})

    longitudinal = families['carla-validation-20261108']
    terminal = families['carla-terminal-20261109']
    check('longitudinal all runs retained', longitudinal['run_count'], 25)
    check('terminal all runs retained', terminal['run_count'], 152)
    check('source unchanged', all(f['source_unchanged'] for f in families.values()), True)
    check('no real model calls', replay['model_calls'], 0)
    metrics = read_json(output/'carla-validation-20261108'/'metrics.json')
    original = next(r for r in metrics if r['source'] == 'expanded-01/reverse-slow-1.json')
    brake = original['analysis']['metrics']['brake_response']
    check('command i to response i+1 pairs', brake['sample_count'], 59)
    check('all selected next speeds below .05', brake['next_speed_below_0_05_count'], 59)
    check('request acceleration matches historical measurement',
          math.isclose(brake['mean_request_mps2'], -.2950186221813932, abs_tol=1e-10), True)
    check('response acceleration matches historical measurement',
          math.isclose(brake['mean_response_mps2'], -5.29457888765962, abs_tol=1e-10), True)
    batches = {b['batch']: b for b in longitudinal['batches']}
    check('formal brake matrix denominator', batches['brake-regression-01']['comparison']['unique_runs'], 9)
    check('formal brake matrix outcomes', batches['brake-regression-01']['comparison']['outcomes'],
          {'succeeded': 6, 'timed_out': 3})
    check('probe separate', batches['brake-probe-01']['comparison']['unique_runs'], 1)
    batches = {b['batch']: b for b in terminal['batches']}
    for name in ['mpc-final', 'stanley-final']:
        check(name+' failures retained', batches[name]['comparison']['outcomes'], {'failed': 15})
        check(name+' cannot recompute null numeric samples', batches[name]['state'], 'insufficient_evidence')
    for name in ['stanley-01', 'stanley-02']:
        check(name+' regression retained', batches[name]['comparison']['outcomes'],
              {'succeeded': 12, 'timed_out': 3})
    for name in ['mpc-verified', 'stanley-verified']:
        check(name+' production outcomes', batches[name]['comparison']['outcomes'], {'succeeded': 15})
    result = {'schema_version': 'replay-check/v1', 'passed': all(c['passed'] for c in checks),
              'checks': checks, 'human_gold_review': 'pending',
              'scope': 'fixed historical engineering regression; no held-out generalization claim'}
    atomic_write(output/'verification.json', encode(result))
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    result = verify(args.output)
    print(json.dumps({'passed': result['passed'], 'checks': len(result['checks'])}))
    raise SystemExit(0 if result['passed'] else 1)
