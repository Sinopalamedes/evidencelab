import importlib.util
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from evidencelab.packages import read_json

spec = importlib.util.spec_from_file_location('verify_baseline',
    Path(__file__).resolve().parents[1]/'tools/verify_baseline.py')
baseline = importlib.util.module_from_spec(spec)
spec.loader.exec_module(baseline)


class BaselineTest(unittest.TestCase):
    def test_timeout_keeps_step_receipt_and_captured_log(self):
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary)/'receipt'
            error = subprocess.TimeoutExpired(['uv', '--version'], 120,
                output=b'partial output', stderr=b'partial error')
            with patch.object(baseline.platform, 'system', return_value='Windows'), \
                    patch.object(baseline.subprocess, 'run', side_effect=error):
                result = baseline.verify(output)
            self.assertEqual(result['status'], 'failed')
            self.assertEqual(result['checks'][0]['name'], 'uv-version')
            self.assertTrue(result['checks'][0]['timed_out'])
            self.assertFalse(result['checks'][0]['passed'])
            self.assertIn('partial output', (output/'uv-version.log').read_text(encoding='utf-8'))
            self.assertIn('partial error', (output/'uv-version.log').read_text(encoding='utf-8'))
            self.assertEqual(read_json(output/'baseline.json')['status'], 'failed')
