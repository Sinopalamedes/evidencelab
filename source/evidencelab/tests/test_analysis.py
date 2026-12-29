import tempfile
import unittest
from pathlib import Path

from helpers import mutate, package, raw_run
from evidencelab.analysis import analyze_package, compare_packages


class AnalysisTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)

    def test_metrics_and_next_sample_braking(self):
        root = package(self.base/'a')
        result = analyze_package(root)
        self.assertEqual(result['state'], 'analyzed')
        metrics = result['metrics']
        self.assertAlmostEqual(metrics['cross_track_rms_m']['value'], (.0025/3)**.5)
        self.assertEqual(metrics['brake_response']['sample_count'], 1)
        self.assertAlmostEqual(metrics['brake_response']['mean_response_mps2'], -5.)
        self.assertAlmostEqual(metrics['brake_response']['mean_request_mps2'], -.3)
        self.assertEqual(metrics['final_position_error_m']['value'], 1.)
        self.assertIn('/samples/1/state/speed_mps', str(result['citations']))

    def test_bad_time_or_field_prevents_normal_metrics(self):
        for kind in ['time', 'frame', 'field']:
            raw = raw_run()
            if kind == 'time':
                raw['samples'][1]['sim_time_s'] = 4.
            if kind == 'frame':
                raw['samples'][1]['frame'] = 1
            if kind == 'field':
                del raw['samples'][1]['state']['speed_mps']
            root = package(self.base/kind, raw=raw)
            result = analyze_package(root)
            self.assertEqual(result['state'], 'insufficient_evidence')
            self.assertEqual(result['metrics'], {})

    def test_unknown_alignment_does_not_guess(self):
        root = package(self.base/'a')
        mutate(root, lambda d: d['timing'].update(alignment='unknown'))
        result = analyze_package(root)
        self.assertIsNone(result['metrics']['brake_response']['mean_response_mps2'])
        self.assertIn('alignment_unknown', str(result['gaps']))

    def test_identity_mismatch(self):
        root = package(self.base/'a')
        mutate(root, lambda d: d.update(run_id='wrong'))
        self.assertEqual(analyze_package(root)['state'], 'insufficient_evidence')

    def test_contradictory_producer_outcome_is_not_normal_analysis(self):
        root = package(self.base/'a')
        mutate(root, lambda d: d['execution'].update(outcome='succeeded'))
        self.assertEqual(analyze_package(root)['state'], 'insufficient_evidence')

    def test_comparison_dedup_and_explicit_differences(self):
        a = package(self.base/'a')
        b = package(self.base/'b', run_id='run-2')
        mutate(b, lambda d: d['inputs'].update(model='other'))
        result = compare_packages([a, a, b])
        self.assertEqual(result['unique_runs'], 2)
        self.assertFalse(result['causal_comparison'])
        self.assertIn('inputs.model', str(result['differences']))
        self.assertEqual(result['outcomes']['timed_out'], 2)
        self.assertTrue(result['unknowns'])

    def test_conflicting_run_is_not_counted_twice(self):
        a = package(self.base/'a')
        b = package(self.base/'b')
        mutate(b, lambda d: d['inputs'].update(model='other'))
        with self.assertRaisesRegex(ValueError, 'identity_conflict'):
            compare_packages([a, b])
