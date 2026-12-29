import hashlib
import json
from pathlib import Path


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False), encoding='utf-8')


def raw_run():
    return {
        'run_id': 'run-1', 'status': 'failed', 'reason': 'EXECUTION_TIMEOUT',
        'profile': {'map': 'Town01', 'vehicle': 'prius', 'brake_gain': 0.5},
        'reference_sha256': 'a' * 64, 'source_sha256': {'control.py': 'b' * 64},
        'effective_control': {'dt': 0.1, 'stop_speed': 0.05},
        'reference_world_rear_axle_m': [[0, 0], [2, 0]],
        'samples': [
            {'frame': i+1, 'sim_time_s': t, 'state': {'x_m': t, 'y_m': 0,
             'speed_mps': v}, 'control': {'acceleration_mps2': -0.3},
             'actuator': {'brake': b}, 'cross_track_error_m': e, 'solve_s': 0.001,
             'diagnostics': {'target_speed_mps': 0.5}}
            for i, (t, v, b, e) in enumerate([(5., .5, .1, .03), (5.1, 0., 0., .04),
                                             (5.2, .2, 0., 0.)])],
        'stop_verified': True, 'cleanup_errors': [], 'observation_errors': [],
        'final_state': {'x_m': 1, 'y_m': 0, 'speed_mps': 0},
    }


def package(root, run_id='run-1', raw=None):
    root = Path(root)
    data = raw or raw_run()
    data['run_id'] = run_id
    write_json(root / 'raw.json', data)
    sha = hashlib.sha256((root / 'raw.json').read_bytes()).hexdigest()
    manifest = {
        'schema_version': 'experiment-evidence/v1', 'record_kind': 'synthetic_example',
        'project_id': '02-autoware-carla-mpc', 'run_id': run_id,
        'experiment_id': 'synthetic-family', 'parent_run_id': None,
        'source': {'snapshot_manifest': data.get('source_sha256'), 'revision': None,
                   'dirty': None, 'unknown_reason': 'synthetic'},
        'environment': {'simulator': 'synthetic'},
        'inputs': {'scenario_id': 'reverse-slow', 'effective_config': data['profile'],
                   'config_sha256': 'c'*64, 'reference_sha256': data['reference_sha256'],
                   'model': 'prius', 'seed': None, 'controller': 'mpc',
                   'threshold_version': 'synthetic'},
        'timing': {'clock': 'simulation', 'unit': 's',
                   'alignment': 'command at i to response at i+1'},
        'execution': {'outcome': 'timed_out', 'error_code': 'EXECUTION_TIMEOUT',
                      'exit_code': None},
        'artifacts': [{'role': 'result', 'path': 'raw.json', 'sha256': sha,
                       'locator_kind': 'json_pointer', 'format': 'carla-p1-json/v1'}],
        'integrity': {'state': 'partial', 'missing': ['seed'], 'dropped_samples': None},
        'metrics': [], 'lifecycle': {'stop_verified': True, 'cleanup_verified': True},
    }
    write_json(root / 'manifest.json', manifest)
    return root


def mutate(root, change):
    path = root / 'manifest.json'
    data = json.loads(path.read_text(encoding='utf-8'))
    change(data)
    write_json(path, data)
