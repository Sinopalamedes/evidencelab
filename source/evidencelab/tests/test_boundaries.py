import hashlib
import importlib.util
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from helpers import mutate, package, raw_run, write_json
from evidencelab.analysis import analyze_package
from evidencelab.workflow import Service

spec = importlib.util.spec_from_file_location('replay_history',
                    Path(__file__).resolve().parents[1]/'tools'/'replay_history.py')
replay_module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(replay_module)


class BoundariesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)

    def test_replay_refuses_all_overlaps_before_any_write(self):
        root = self.base/'carla-validation-20261108'
        write_json(root/'batch'/'a.json', raw_run())
        write_json(root/'summary.json', {'original': True})
        before = {str(p.relative_to(root)): p.read_bytes() for p in root.rglob('*') if p.is_file()}
        for output in [self.base, root, root/'output']:
            with self.subTest(output=output), self.assertRaisesRegex(ValueError, 'overlap'):
                replay_module.replay([root], output)
        after = {str(p.relative_to(root)): p.read_bytes() for p in root.rglob('*') if p.is_file()}
        self.assertEqual(before, after)

    def test_raw_wrong_shape_missing_fields_and_overflow_are_evidence_gaps(self):
        for kind in ['array', 'missing', 'overflow', 'tiny_dt']:
            with self.subTest(kind=kind):
                root = package(self.base/kind)
                raw = raw_run()
                if kind == 'array':
                    raw = []
                elif kind == 'missing':
                    del raw['status']
                    del raw['reason']
                elif kind == 'overflow':
                    raw['samples'][0]['cross_track_error_m'] = 1e308
                else:
                    raw['samples'][0]['sim_time_s'] = 5.
                    raw['samples'][1]['sim_time_s'] = 5.000000000000001
                    raw['samples'][0]['state']['speed_mps'] = 1e308
                write_json(root/'raw.json', raw)
                sha = hashlib.sha256((root/'raw.json').read_bytes()).hexdigest()
                mutate(root, lambda d: d['artifacts'][0].update(sha256=sha))
                result = analyze_package(root)
                self.assertIn(result['state'], ['analyzed', 'insufficient_evidence'])
                # Regardless of representation limits, no non-finite result is published.
                import json
                json.dumps(result, allow_nan=False)
                service = Service(self.base/('work-'+kind))
                task = service.create([root], '检查异常输入')['task_id']
                self.assertIn(service.run(task)['state'], ['completed', 'insufficient_evidence'])

    def test_overlapping_service_does_not_touch_input(self):
        root = package(self.base/'input')
        before = set(root.iterdir())
        with self.assertRaisesRegex(ValueError, 'overlap'):
            Service(root).create([root], '检查')
        self.assertEqual(before, set(root.iterdir()))

    @unittest.skipUnless(os.name == 'nt', 'Windows junction behavior')
    def test_junction_outputs_rejected(self):
        root = package(self.base/'input')
        workspace = self.base/'work'
        workspace.mkdir()
        before = {str(p.relative_to(root)): p.read_bytes() for p in root.rglob('*') if p.is_file()}
        for name in ['reports', 'packages', 'locks']:
            junction = workspace/name
            result = subprocess.run(['cmd', '/c', 'mklink', '/J', str(junction), str(root)],
                                    capture_output=True)
            self.assertEqual(result.returncode, 0)
            try:
                try:
                    service = Service(workspace)
                    task = service.create([root], '检查')['task_id']
                    self.assertNotEqual(service.run(task)['state'], 'completed')
                except (ValueError, OSError):
                    pass
            finally:
                junction.rmdir()  # Removes only the junction itself, never target contents.
        after = {str(p.relative_to(root)): p.read_bytes() for p in root.rglob('*') if p.is_file()}
        self.assertEqual(before, after)
