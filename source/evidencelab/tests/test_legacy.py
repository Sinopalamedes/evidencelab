import tempfile
import unittest
from pathlib import Path

from helpers import raw_run, write_json
from evidencelab.legacy import adapt_history
from evidencelab.packages import inspect_package


class LegacyTest(unittest.TestCase):
    def test_copy_raw_preserve_failures_and_missing_metadata(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            root = base/'carla-terminal-20261109'
            a = raw_run()
            a['reason'] = 'SOLVER_FAILED'
            a['samples'] = []
            write_json(root/'mpc-final'/'a.json', a)
            write_json(root/'summary.json', [{'status': 'passed'}])
            before = (root/'mpc-final'/'a.json').read_bytes()
            result = adapt_history(root, base/'out')
            self.assertEqual(len(result['packages']), 1)
            imported = inspect_package(Path(result['packages'][0]))
            self.assertEqual(imported['state'], 'verified')
            self.assertEqual(imported['manifest']['execution']['outcome'], 'failed')
            self.assertEqual(imported['manifest']['integrity']['state'], 'partial')
            self.assertEqual((root/'mpc-final'/'a.json').read_bytes(), before)
            self.assertEqual(result['outcomes']['failed'], 1)
            again = adapt_history(root, base/'out')
            self.assertEqual(result['packages'], again['packages'])

    def test_adapter_rejects_unknown_family_and_overlap(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)/'unknown'
            root.mkdir()
            with self.assertRaisesRegex(ValueError, 'unsupported_history'):
                adapt_history(root, Path(temp)/'out')
