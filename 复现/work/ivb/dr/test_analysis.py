import unittest
from analyze_diagnostics import binary_stats, unique_index, match_coverage


class AnalysisTests(unittest.TestCase):
    def test_denominators_and_directions(self):
        s = binary_stats([(True, True), (True, False), (False, True), (False, False)])
        self.assertEqual(s['disagreements'], 2)
        self.assertEqual(s['dr_all_matched'], .5)
        self.assertAlmostEqual(s['dr_positive_union'], 2 / 3)
        self.assertEqual((s['B_only_positive'], s['C_only_positive']), (1, 1))

    def test_no_events_is_not_zero_disagreement(self):
        s = binary_stats([])
        self.assertIsNone(s['dr_all_matched'])
        self.assertIsNone(s['dr_positive_union'])

    def test_all_negative_has_no_positive_union(self):
        s = binary_stats([(False, False)])
        self.assertEqual(s['dr_all_matched'], 0)
        self.assertIsNone(s['dr_positive_union'])

    def test_conflicting_repeated_identity_is_rejected(self):
        with self.assertRaises(ValueError):
            unique_index([{'id': 1, 'y': 0}, {'id': 1, 'y': 1}],
                         lambda r: r['id'], lambda r: r['y'], 'example')

    def test_identical_repeated_calls_are_counted(self):
        index, counts = unique_index([{'id': 1, 'y': 1}] * 3,
                         lambda r: r['id'], lambda r: r['y'], 'example')
        self.assertEqual(len(index), 1)
        self.assertEqual(counts['duplicate_rows'], 2)

    def test_pooled_coverage_does_not_hide_unmatched_direction(self):
        left = {k: {'direction': 'large'} for k in range(9)}
        right = dict(left)
        left['only-B'] = {'direction': 'small'}
        right['only-C'] = {'direction': 'small'}
        c = match_coverage(left, right, 'direction')
        self.assertEqual(c['B_match_fraction'], .9)
        self.assertEqual(c['by_category']['small']['B_match_fraction'], 0)
        self.assertEqual(c['by_category']['large']['B_match_fraction'], 1)
        self.assertEqual(c['by_category']['small']['C_unmatched'], 1)

    def test_direction_present_on_one_side_has_undefined_other_coverage(self):
        c = match_coverage({1: {'channel': 'PSSCH'}}, {}, 'channel')
        self.assertEqual(c['by_category']['PSSCH']['B_match_fraction'], 0)
        self.assertIsNone(c['by_category']['PSSCH']['C_match_fraction'])


if __name__ == '__main__':
    unittest.main()
