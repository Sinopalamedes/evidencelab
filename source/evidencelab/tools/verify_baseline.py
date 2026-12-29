"""Offline baseline acceptance through tests, reproducible build and a fresh wheel installation."""
import argparse
import importlib.util
import json
import os
import platform
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

from evidencelab.packages import atomic_write, digest, disjoint, encode, output_path

PROJECT = Path(__file__).resolve().parents[1]


def source_files():
    files = [PROJECT/name for name in ['pyproject.toml', 'uv.lock', 'README.md', '.gitignore']]
    for folder in ['src', 'tests', 'tools', 'docs']:
        files.extend(p for p in (PROJECT/folder).rglob('*') if p.is_file()
                     and '__pycache__' not in p.parts and p.suffix in {'.py', '.md', '.json'})
    return sorted(files)


def fingerprint(files):
    return {p.relative_to(PROJECT).as_posix(): digest(p.read_bytes()) for p in files}


def canonical_report(report):
    """Task IDs identify executions and are the sole variable in the fixed smoke report."""
    normalized = dict(report)
    normalized.pop('task_id', None)
    return digest(encode(normalized))


def verify(output: Path) -> dict:
    output = output_path(output)
    for name in ['src', 'tests', 'tools', 'docs', '.venv', '.uv-cache', 'pyproject.toml', 'uv.lock']:
        disjoint(PROJECT/name, output)
    output.mkdir(parents=True, exist_ok=False)
    checks = []
    receipt = {'schema_version': 'software-baseline/v1', 'status': 'running',
               'python': platform.python_version(), 'platform': platform.system(),
               'checks': checks, 'fixture_kind': 'synthetic_example', 'model_calls': 0,
               'scope': 'Windows Python3.12 offline local-cache clean environment'}
    environment = {**os.environ, 'PYTHONUTF8': '1', 'LANGCHAIN_TRACING_V2': 'false',
                   'LANGSMITH_TRACING': 'false', 'UV_CACHE_DIR': str(PROJECT/'.uv-cache')}
    for key in ['PYTHONPATH', 'PYTHONHOME']:
        environment.pop(key, None)

    def run(name, command, cwd=PROJECT, expected=0, timeout=120):
        started = time.monotonic()
        try:
            result = subprocess.run([str(p) for p in command], cwd=cwd, env=environment,
                                    capture_output=True, encoding='utf-8', errors='replace',
                                    timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            stdout, stderr = exc.stdout or '', exc.stderr or ''
            if isinstance(stdout, bytes):
                stdout = stdout.decode('utf-8', errors='replace')
            if isinstance(stderr, bytes):
                stderr = stderr.decode('utf-8', errors='replace')
            atomic_write(output/(name+'.log'), (stdout+'\n'+stderr).encode('utf-8'))
            checks.append({'name': name, 'exit_code': None, 'expected': expected,
                           'seconds': round(time.monotonic()-started, 3),
                           'passed': False, 'timed_out': True})
            raise ValueError('check_timed_out:'+name) from exc
        atomic_write(output/(name+'.log'),
                     (result.stdout+'\n'+result.stderr).encode('utf-8'))
        checks.append({'name': name, 'exit_code': result.returncode, 'expected': expected,
                       'seconds': round(time.monotonic()-started, 3),
                       'passed': result.returncode == expected})
        print(json.dumps(checks[-1]), flush=True)
        if result.returncode != expected:
            raise ValueError('check_failed:'+name)
        return result.stdout

    def check(name, passed):
        checks.append({'name': name, 'passed': bool(passed)})
        if not passed:
            raise ValueError('check_failed:'+name)

    try:
        uv = shutil.which('uv')
        if uv is None:
            raise ValueError('uv_not_found')
        files = source_files()
        source_snapshot = {p: p.read_bytes() for p in files}
        before = {p.relative_to(PROJECT).as_posix(): digest(data)
                  for p, data in source_snapshot.items()}
        receipt['source_sha256'] = before
        receipt['uv_version'] = run('uv-version', [uv, '--version']).strip()
        run('lock-check', [uv, 'lock', '--check', '--offline'])
        run('tests', [sys.executable, '-m', 'unittest', 'discover', '-s', 'tests', '-v'])
        run('ruff', [uv, 'run', '--locked', '--offline', 'ruff', 'check', 'src', 'tools', 'tests'])
        for name in ['build-a', 'build-b']:
            run(name, [uv, 'build', '--offline', '--wheel', '--out-dir', output/name])
        wheel = next((output/'build-a').glob('*.whl'))
        second_wheel = next((output/'build-b').glob('*.whl'))
        check('wheel-byte-reproducibility', wheel.read_bytes() == second_wheel.read_bytes())
        receipt['wheel_sha256'] = digest(wheel.read_bytes())
        run('export-lock', [uv, 'export', '--locked', '--offline', '--no-dev',
                           '--no-emit-project', '-o', output/'requirements.txt'])
        run('fresh-venv', [uv, 'venv', '--offline', '--python', sys.executable, output/'venv'])
        scripts = output/'venv'/('Scripts' if os.name == 'nt' else 'bin')
        python = scripts/('python.exe' if os.name == 'nt' else 'python')
        run('locked-install', [uv, 'pip', 'sync', '--offline', '--require-hashes', '--python',
                              python, output/'requirements.txt'])
        run('wheel-install', [uv, 'pip', 'install', '--offline', '--no-deps',
                             '--python', python, wheel])
        run('dependency-check', [uv, 'pip', 'check', '--python', python])
        metadata = ('import importlib.metadata as m,json; '
                    'print(json.dumps({d.metadata["Name"].lower():d.version '
                    'for d in m.distributions()},sort_keys=True))')
        installed = json.loads(run('installed-versions', [python, '-c', metadata], cwd=output))
        receipt['installed_versions'] = installed
        # A fixture shared with regression tests keeps the smoke case explicit and maintained.
        spec = importlib.util.spec_from_file_location('baseline_fixture', PROJECT/'tests/helpers.py')
        fixture = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(fixture)
        package = fixture.package(output/'input')
        input_before = {p.name: digest(p.read_bytes()) for p in package.iterdir() if p.is_file()}
        executable = scripts/('evidencelab.exe' if os.name == 'nt' else 'evidencelab')

        def cli(name, *args, expected=0):
            stdout = run(name, [executable, '--workspace', output/'workspace', *args],
                         cwd=output, expected=expected)
            return json.loads(stdout)

        queued = cli('budget-stop', 'diagnose', package, '--question', '基线固定回放',
                     '--max-steps', '1', expected=2)
        check('budget-state', queued['state'] == 'budget_exhausted')
        completed = cli('resume', 'resume', queued['task_id'], '--max-steps', '10')
        check('completed-state', completed['state'] == 'completed')
        first = cli('report-a', 'report', queued['task_id'])
        repeated = cli('repeat-run', 'diagnose', package, '--question', '基线固定回放')
        second = cli('report-b', 'report', repeated['task_id'])
        check('repeatable-report', canonical_report(first) == canonical_report(second))
        receipt['semantic_report_sha256'] = canonical_report(first)
        cli('terminal-resume', 'resume', queued['task_id'])
        check('terminal-report-idempotence', first == cli('report-again', 'report', queued['task_id']))
        cancelled = cli('queue', 'diagnose', package, '--question', '取消验证', '--queue')
        cli('cancel', 'cancel', cancelled['task_id'], expected=2)
        terminal = cli('cancelled-resume', 'resume', cancelled['task_id'], expected=2)
        check('cancelled-is-terminal', terminal['state'] == 'cancelled')
        invalid = cli('invalid-budget', 'diagnose', package, '--question', '参数验证',
                      '--max-steps', '-1', expected=1)
        check('invalid-budget-code', invalid['error']['code'] == 'invalid_budget')
        check('input-unchanged', input_before == {
            p.name: digest(p.read_bytes()) for p in package.iterdir() if p.is_file()})
        check('source-unchanged', before == fingerprint(source_files()))
        # Fixed metadata makes this source archive reproducible across output directories.
        archive = output/'baseline-source.zip'
        with zipfile.ZipFile(archive, 'w', compression=zipfile.ZIP_DEFLATED) as bundle:
            for path in files:
                info = zipfile.ZipInfo(path.relative_to(PROJECT).as_posix(),
                                       date_time=(2020, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                bundle.writestr(info, source_snapshot[path])
        receipt['source_archive_sha256'] = digest(archive.read_bytes())
        receipt['status'] = 'passed'
    except Exception as exc:
        receipt['status'] = 'failed'
        receipt['error'] = {'kind': type(exc).__name__,
                            'code': str(exc) if isinstance(exc, ValueError) else 'verification_error'}
    atomic_write(output/'baseline.json', encode(receipt))
    return receipt


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', required=True, type=Path,
                        help='A new directory for logs, clean environment and baseline receipt')
    args = parser.parse_args()
    result = verify(args.output)
    print(json.dumps({'status': result['status'], 'checks': len(result['checks'])}))
    raise SystemExit(0 if result['status'] == 'passed' else 1)
