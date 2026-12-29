import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from helpers import package


class CliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.root = package(self.base/'input')

    def cli(self, *args):
        result = subprocess.run([sys.executable, '-X', 'utf8', '-m', 'evidencelab',
            '--workspace', str(self.base/'work'), *map(str, args)], capture_output=True,
            text=True, encoding='utf-8', env={**os.environ, 'PYTHONUTF8': '1',
            'LANGCHAIN_TRACING_V2': 'false', 'LANGSMITH_TRACING': 'false'})
        return result, json.loads(result.stdout)

    def test_cli_diagnose_status_report(self):
        result, data = self.cli('diagnose', self.root, '--question', '为什么失败')
        self.assertEqual(result.returncode, 0, result.stderr)
        task = data['task_id']
        self.assertEqual(data['state'], 'completed')
        result, report = self.cli('report', task)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(report['model_calls'], 0)
        result, status = self.cli('status', task)
        self.assertEqual(status['state'], 'completed')

    def test_cli_budget_resume_and_bad_input(self):
        result, data = self.cli('diagnose', self.root, '--question', '失败', '--max-steps', 1)
        self.assertEqual(result.returncode, 2, result.stderr)
        task = data['task_id']
        result, data = self.cli('resume', task, '--max-steps', 10)
        self.assertEqual(result.returncode, 0, result.stderr)
        result, data = self.cli('import', self.root)
        self.assertEqual(result.returncode, 0, result.stderr)
        result, data = self.cli('compare', self.root, self.root)
        self.assertEqual(data['unique_runs'], 1)
        result, data = self.cli('status', '../escape')
        self.assertEqual(result.returncode, 1)
        self.assertEqual(data['error']['code'], 'invalid_task_id')

    def test_cli_cancel_queued_and_schema_export(self):
        result, data = self.cli('diagnose', self.root, '--question', '失败', '--queue')
        self.assertEqual(data['state'], 'queued')
        result, data = self.cli('cancel', data['task_id'])
        self.assertEqual(data['state'], 'cancelled')
        self.assertEqual(result.returncode, 2)
        result, data = self.cli('schema')
        self.assertEqual(result.returncode, 0)
        self.assertIn('properties', data)
