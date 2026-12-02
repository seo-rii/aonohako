import unittest
from fractions import Fraction

from price import estimate, memory_observation


class MemoryPriceTests(unittest.TestCase):
    def test_missing_sample_and_saturated_share(self):
        self.assertEqual(memory_observation(dict(wait_target_ns=7, wait_max_rss_kb=36)), 0)
        self.assertEqual(memory_observation(dict(wait_target_ns=7, wait_max_rss_kb=36, sampled_anon_rss_peak_kb=48)), 7)
        self.assertEqual(memory_observation(dict(wait_target_ns=7, wait_max_rss_kb=36, sampled_anon_rss_peak_kb=9)), Fraction(7, 4))

    def test_invalid_sample(self):
        with self.assertRaises(ValueError):
            memory_observation(dict(wait_target_ns=7, wait_max_rss_kb=0, sampled_anon_rss_peak_kb=1))

    def test_two_stage_aggregation(self):
        adjusted = [[3, 3, 99], [1] * 3, [4] * 3, [5] * 3, [70, 2, 2]]
        memory = [[9] * 3, [2] * 3, [5] * 3, [3] * 3, [100, 4, 4]]
        want = 581027 + Fraction(278387 * 2 + 488822 * 3 + 232424 * 3, 1000000)
        self.assertEqual(estimate(adjusted, memory), want)
        with self.assertRaises(ValueError):
            estimate(adjusted[:4], memory)
