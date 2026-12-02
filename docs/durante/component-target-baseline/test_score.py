from fractions import Fraction as F
import unittest

from score import estimate, fleet, scale, training_case


class ClockTest(unittest.TestCase):
    def test_minimax_centres_extremes(self):
        price = scale({"a": 80, "b": 95, "c": 160}, {"a": 100, "b": 100, "c": 100})
        self.assertEqual(price, F(5, 6))
        self.assertEqual(1 - price * F(4, 5), price * F(8, 5) - 1)

    def test_split_baseline_before_clamp(self):
        row = dict(wait_user_ns=70, wait_system_ns=50, wait_target_ns=90,
                   rusage_baseline_user_ns=25, rusage_baseline_system_ns=5,
                   rusage_baseline_ns=30, wait_minor_faults=1, wait_max_rss_kb=4)
        rates = dict(user_ns=F(2), system_ns=F(3))
        self.assertEqual(estimate(row, rates, target=True), 90)
        self.assertEqual(estimate(row, rates, target=False), 140)
        with self.assertRaises(ValueError):
            estimate(dict(row, rusage_baseline_user_ns=26), rates, target=True)

    def test_both_dreaming_inputs_held_out(self):
        for runtime in ("js", "jvm", "beam", "pypy"):
            for problem in ("dreaming-long-path", "dreaming-many-trees", "contest-kmp", "contest-fenwick"):
                self.assertFalse(training_case(runtime + "-" + problem))
        with self.assertRaises(ValueError):
            fleet({}, {}, target=True)
