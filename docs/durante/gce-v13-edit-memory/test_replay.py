from fractions import Fraction
import unittest

import replay


class ShadowMemory(unittest.TestCase):
    def test_historical_fit_uses_separate_medians(self):
        def sample(t, w, m):
            return dict(native_ns=t, work=w, memory_kib=m)
        first = [sample(2, 1, 1), sample(3, 3, 1), sample(4, 4, 2)]
        second = [sample(6, 4, 4)]
        price = replay.fit(first, second)
        self.assertEqual(price, 1)
        self.assertEqual(replay.estimates(dict(second[0], estimate_ns=1), replay.medians(first), price),
                         dict(v13=1, work=4, memory=6))
        with self.assertRaises(ValueError):
            replay.fit(first, first)

    def test_missing_memory_keeps_basic_model_only(self):
        for bad in (None, 0, False, -2):
            self.assertEqual(replay.features(dict(work_measurement=dict(instructions=10, rep_bytes=3),
                                                  memory_kb=bad)), (13, None))
        estimates = replay.estimates(dict(work=13, memory_kib=None, estimate_ns=11),
                                     dict(native_ns=10, work=13, memory_kib=2), Fraction(3))
        self.assertEqual(estimates, {"work":10, "memory":None, "v13":11})
        self.assertEqual(replay.verdict([None, 9], 10), "unavailable")

    def test_posthoc_bound_includes_intercept_and_all_observations(self):
        wide = [dict(work=100, memory_kib=200, native_ns=t) for t in (50, 55)]
        narrow = [dict(work=80, memory_kib=100, native_ns=t) for t in (110, 120)]
        bound = replay.full_table_bound(narrow, wide)
        self.assertEqual(bound["score_ratio_upper"], "1")
        self.assertEqual(bound["native_ratio_lower"], "2")
        self.assertTrue(bound["both_within_20_impossible"])
        narrow[0]["work"] = 150
        self.assertFalse(replay.full_table_bound(narrow, wide)["both_within_20_impossible"])

    def test_equality_and_mixed_verdicts(self):
        self.assertEqual(replay.verdict([10, 10], 10), "AC")
        self.assertEqual(replay.verdict([10, Fraction(101, 10)], 10), "mixed")
        self.assertEqual(replay.outcome("mixed", "AC"), "issued_on_native_mixed")
        self.assertEqual(replay.outcome("AC", "TLE"), "wrong_TLE")
