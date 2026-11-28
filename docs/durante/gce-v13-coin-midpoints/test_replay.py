from fractions import Fraction
import unittest

import replay


class CoinIntervalTransferTests(unittest.TestCase):
    def test_prior_upper_only_can_expand(self):
        prior = {"bounds": ["1/2", "5/4"], "boots": {
            k: {"groups": {"a": {"native_over_scaled": "3/8"}, "b": {"native_over_scaled": x}}}
            for k, x in (("primary", "3/2"), ("repeat", "6/5"))}}
        self.assertEqual(replay.bounds_from_training(prior)["expanded"], (Fraction(1, 2), Fraction(3, 2)))
        prior["boots"]["primary"]["groups"]["b"]["native_over_scaled"] = "1"
        self.assertEqual(replay.bounds_from_training(prior)["expanded"], (Fraction(1, 2), Fraction(5, 4)))

    def test_mixed_truth_is_reported_as_an_issuance(self):
        cells = [dict(native="TLE", expanded="AC"), dict(native="mixed", expanded="TLE"),
                 dict(native="AC", expanded="defer"), dict(native="mixed", expanded="mixed")]
        self.assertEqual(replay.score_cells(cells, "expanded"), dict(cells=4, issued=2, issued_AC=1, incorrect_AC=1,
                         issued_TLE=1, issued_on_native_mixed=1, deferred=1, mixed_predictions=1))
