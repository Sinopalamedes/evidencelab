import tempfile
import unittest
from pathlib import Path

from helpers import mutate, package
from evidencelab.packages import inspect_package, import_package


class PackagesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.root = package(self.base / 'input')

    def test_verified_bytes_preserve_partial_and_production_outcome(self):
        result = inspect_package(self.root)
        self.assertEqual(result['state'], 'verified')
        self.assertEqual(result['manifest']['integrity']['state'], 'partial')
        self.assertEqual(result['manifest']['execution']['outcome'], 'timed_out')

    def test_missing_and_bad_hash_are_distinct(self):
        (self.root / 'raw.json').write_text('{}', encoding='utf-8')
        self.assertIn('hash_mismatch', str(inspect_package(self.root)['errors']))
        (self.root / 'raw.json').unlink()
        self.assertIn('missing_file', str(inspect_package(self.root)['errors']))

    def test_reject_unsafe_paths(self):
        for path in ['../outside', '/etc/passwd', 'C:\\secret', '\\\\host\\file',
                     'raw.json:stream', '..\\secret', '']:
            with self.subTest(path=path):
                mutate(self.root, lambda d: d['artifacts'][0].update(path=path))
                self.assertNotEqual(inspect_package(self.root)['state'], 'verified')

    def test_schema_and_outcome_and_required_fields(self):
        for key, value in [('schema_version', 'future/v2'), ('run_id', '')]:
            root = package(self.root)
            mutate(root, lambda d: d.update({key: value}))
            self.assertEqual(inspect_package(root)['state'], 'invalid')
        package(self.root)
        mutate(self.root, lambda d: d['execution'].update(outcome='passed'))
        self.assertEqual(inspect_package(self.root)['state'], 'invalid')

    def test_duplicate_artifact_and_nonfinite_json_rejected(self):
        mutate(self.root, lambda d: d['artifacts'].append(d['artifacts'][0].copy()))
        self.assertEqual(inspect_package(self.root)['state'], 'invalid')
        (self.root / 'manifest.json').write_text('{"schema_version":NaN}')
        self.assertEqual(inspect_package(self.root)['state'], 'invalid')

    def test_snapshot_idempotence_and_conflict(self):
        before = (self.root / 'raw.json').read_bytes()
        workspace = self.base / 'work'
        one = import_package(self.root, workspace)
        two = import_package(self.root, workspace)
        self.assertEqual(one['package_id'], two['package_id'])
        self.assertEqual((Path(one['root']) / 'raw.json').read_bytes(), before)
        mutate(self.root, lambda d: d['integrity'].update(missing=['different']))
        with self.assertRaisesRegex(ValueError, 'identity_conflict'):
            import_package(self.root, workspace)
        self.assertEqual((self.root / 'raw.json').read_bytes(), before)

    def test_refuse_overlapping_output_and_unverified_input(self):
        for workspace in [self.root, self.root / 'work', self.base]:
            with self.assertRaisesRegex(ValueError, 'overlap'):
                import_package(self.root, workspace)
        (self.root / 'raw.json').unlink()
        with self.assertRaisesRegex(ValueError, 'unverified'):
            import_package(self.root, self.base / 'work')

    def test_missing_hash_is_gap_not_verified(self):
        mutate(self.root, lambda d: d['artifacts'][0].update(sha256=None))
        self.assertEqual(inspect_package(self.root)['state'], 'incomplete')

    def test_duplicate_json_keys_rejected(self):
        (self.root / 'manifest.json').write_text('{"run_id":"a","run_id":"b"}')
        self.assertEqual(inspect_package(self.root)['state'], 'invalid')
