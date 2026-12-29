import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from helpers import package
from evidencelab.workflow import Service


class WorkflowTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.root = package(self.base/'input')
        self.workspace = self.base/'work'
        self.service = Service(self.workspace)

    def create(self, **kwargs):
        return self.service.create([self.root], '为什么超时？', **kwargs)['task_id']

    def test_actual_graph_completed_with_valid_citations_and_idempotent_report(self):
        task = self.create()
        result = self.service.run(task)
        self.assertEqual(result['state'], 'completed')
        report = self.service.report(task)
        self.assertEqual(report['diagnostic_mode'], 'deterministic_rules')
        self.assertEqual(report['model_calls'], 0)
        self.assertTrue(report['facts'])
        self.assertTrue(report['hypotheses'])
        self.assertTrue(report['citations'])
        path = self.workspace/'reports'/task/'report.json'
        before = path.stat().st_mtime_ns
        self.assertEqual(self.service.resume(task)['state'], 'completed')
        self.assertEqual(path.stat().st_mtime_ns, before)
        self.assertEqual(len(self.service.status(task)['events']), 6)
        self.assertTrue((self.workspace/'checkpoints.sqlite').exists())

    def test_budget_and_cross_process_resume_from_checkpoint(self):
        task = self.create(max_steps=1)
        self.assertEqual(self.service.run(task)['state'], 'budget_exhausted')
        code = ('from pathlib import Path; from evidencelab.workflow import Service; '
                'import json,sys; print(json.dumps(Service(Path(sys.argv[1])).resume('
                'sys.argv[2],max_steps=10)))')
        run = subprocess.run([sys.executable, '-X', 'utf8', '-c', code,
                              str(self.workspace), task], capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(json.loads(run.stdout)['state'], 'completed')
        self.assertEqual(len(self.service.status(task)['events']), 6)

    def test_waiting_for_missing_input_then_resume(self):
        missing = self.base/'later'
        task = self.service.create([missing], '为什么失败')['task_id']
        self.assertEqual(self.service.run(task)['state'], 'waiting_input')
        package(missing)
        self.assertEqual(self.service.resume(task)['state'], 'completed')

    def test_cancel_is_terminal(self):
        task = self.create(max_steps=0)
        self.assertEqual(self.service.run(task)['state'], 'budget_exhausted')
        self.assertEqual(self.service.cancel(task)['state'], 'cancelled')
        self.assertEqual(self.service.resume(task, max_steps=10)['state'], 'cancelled')
        self.assertFalse((self.workspace/'reports'/task/'report.json').exists())

    def test_wall_budget_and_negative_budget(self):
        with self.assertRaises(ValueError):
            self.create(wall_seconds=-1)
        task = self.create(wall_seconds=0)
        self.assertEqual(self.service.run(task)['state'], 'budget_exhausted')
        self.assertEqual(self.service.resume(task, wall_seconds=30)['state'], 'completed')

    def test_snapshot_tamper_before_resume_is_not_published(self):
        task = self.create(max_steps=3)
        self.assertEqual(self.service.run(task)['state'], 'budget_exhausted')
        raw = next((self.workspace/'packages').glob('*/raw.json'))
        raw.write_text('{}', encoding='utf-8')
        self.assertEqual(self.service.resume(task, max_steps=10)['state'], 'failed')
        self.assertFalse((self.workspace/'reports'/task/'report.json').exists())

    def test_no_raw_samples_is_insufficient_not_completed(self):
        from helpers import raw_run
        raw = raw_run()
        raw['samples'] = []
        package(self.root, raw=raw)
        task = self.create()
        self.assertEqual(self.service.run(task)['state'], 'insufficient_evidence')

    def test_bad_task_id_and_unknown_task(self):
        for value in ['../escape', 'missing']:
            with self.assertRaises(ValueError):
                self.service.status(value)

    def test_report_output_tamper_is_detected(self):
        task = self.create()
        self.service.run(task)
        path = self.workspace/'reports'/task/'report.json'
        path.write_text('{}')
        with self.assertRaisesRegex(ValueError, 'report_corrupt'):
            self.service.report(task)

    def test_cancel_during_tool_drops_late_result(self):
        from evidencelab.analysis import analyze_package
        task = self.create()

        def cancel_then_return(root):
            self.service.cancel(task)
            return analyze_package(root)

        with patch('evidencelab.workflow.analyze_package', side_effect=cancel_then_return):
            self.assertEqual(self.service.run(task)['state'], 'cancelled')
        self.assertEqual([e['node'] for e in self.service.status(task)['events']], ['validate'])
        self.assertFalse((self.workspace/'reports'/task/'report.json').exists())

    def test_invalid_resume_budget_preserves_waiting_task(self):
        task = self.create(max_steps=0)
        self.service.run(task)
        before = self.service.status(task)
        for budget in [float('nan'), float('inf'), 1.5, True, 'ten']:
            with self.subTest(budget=repr(budget)):
                with self.assertRaisesRegex(ValueError, 'invalid_budget'):
                    self.service.resume(task, max_steps=budget)
                self.assertEqual(self.service.status(task), before)

    def test_running_task_is_locked_and_hard_kill_can_resume(self):
        task = self.create()
        marker = self.base/'in-tool.txt'
        code = '''
from pathlib import Path
import sys,time
import evidencelab.workflow as workflow
def hold(root):
    Path(sys.argv[3]).write_text('entered',encoding='utf-8')
    time.sleep(60)
workflow.analyze_package = hold
workflow.Service(Path(sys.argv[1])).run(sys.argv[2])
'''
        worker = subprocess.Popen([sys.executable, '-X', 'utf8', '-c', code,
            str(self.workspace), task, str(marker)], stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, env={**os.environ, 'LANGSMITH_TRACING': 'false',
                                         'LANGCHAIN_TRACING_V2': 'false'})
        try:
            deadline = time.monotonic()+15
            while not marker.exists() and worker.poll() is None and time.monotonic() < deadline:
                time.sleep(.05)
            self.assertTrue(marker.exists(), 'worker did not reach metrics')
            before = self.service.status(task)
            with self.assertRaisesRegex(ValueError, 'task_busy'):
                self.service.resume(task, max_steps=99)
            self.assertEqual(self.service.status(task)['payload'], before['payload'])
        finally:
            if worker.poll() is None:
                worker.kill()
            worker.wait(timeout=10)
        self.assertEqual(self.service.resume(task)['state'], 'completed')
        self.assertEqual(len(self.service.status(task)['events']), 6)
        self.assertTrue(self.service.report(task)['facts'])

    def test_unrepresentable_wall_budget_returns_uniform_error(self):
        for value in [10**1000, True, 'seconds']:
            with self.subTest(value_type=type(value).__name__):
                with self.assertRaisesRegex(ValueError, 'invalid_budget'):
                    self.create(wall_seconds=value)
                task = self.create(max_steps=0)
                self.service.run(task)
                before = self.service.status(task)
                with self.assertRaisesRegex(ValueError, 'invalid_budget'):
                    self.service.resume(task, wall_seconds=value)
                self.assertEqual(before, self.service.status(task))
