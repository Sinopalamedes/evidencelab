import unittest

from evidencelab.retrieval import retrieve


class RetrievalTest(unittest.TestCase):
    def test_reviewed_identity_filtered_and_family_leakage_excluded(self):
        records = [
            {'case_id': 'a', 'reviewed': True, 'experiment_id': 'old',
             'model': 'prius', 'controller': 'mpc', 'text': 'brake timeout response',
             'evidence_sha256': 'a'*64},
            {'case_id': 'copy', 'reviewed': True, 'experiment_id': 'old',
             'model': 'prius', 'controller': 'mpc', 'text': 'brake timeout response',
             'evidence_sha256': 'a'*64},
            {'case_id': 'leak', 'reviewed': True, 'experiment_id': 'current',
             'model': 'prius', 'controller': 'mpc', 'text': 'brake timeout response'},
            {'case_id': 'unreviewed', 'reviewed': False, 'experiment_id': 'old',
             'model': 'prius', 'controller': 'mpc', 'text': 'brake timeout response'},
            {'case_id': 'other', 'reviewed': True, 'experiment_id': 'old',
             'model': 'other', 'controller': 'mpc', 'text': 'brake timeout response'},
        ]
        hits = retrieve('brake timeout', records, {'model': 'prius', 'controller': 'mpc'},
                        {'current'})
        self.assertEqual([h['case_id'] for h in hits], ['a'])
        self.assertEqual(retrieve('unrelated', records, {'model': 'prius',
                         'controller': 'mpc'}, {'current'}), [])

    def test_empty_corpus_is_explicit_no_results(self):
        self.assertEqual(retrieve('制动失败', [], {}, set()), [])
