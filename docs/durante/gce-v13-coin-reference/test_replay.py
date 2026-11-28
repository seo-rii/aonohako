import unittest
import replay


class CoinCutoffTests(unittest.TestCase):
    def test_inclusive_adjusted_limit_without_rounding(self):
        self.assertEqual(replay.adjusted(3, 2_000_000, 3, 2)[1], replay.AC)
        self.assertEqual(replay.adjusted(3, 2_000_001, 3, 2)[1], replay.TLE)

    def test_raw_status_and_calibration_remain_separate(self):
        def group(stage, factor, ns, estimate, count):
            return [dict(stage=stage, factor=factor, native_ns=ns, estimate_ns=estimate,
                         native=replay.TLE if factor == "2" else replay.AC, source="cpu_time",
                         raw=replay.TLE)] * count
        rows = (group("before", "ample", 5_000_000, 10_000_000, 5) +
                group("after", "ample", 19_000_000, 1_000_000, 3) +
                group("alternatives", "ample", 11_000_000, 15_000_000, 5) +
                group("alternatives", "2", 11_000_000, 15_000_000, 5))
        result = replay.evaluate(rows)
        self.assertTrue(result["confirmed"])
        self.assertEqual(result["limit_ms"], 10)
        self.assertEqual(result["verdict_counts"]["raw"], {replay.TLE: 5})
        rows[-1] = dict(rows[-1], native=replay.AC)
        self.assertFalse(replay.evaluate(rows)["confirmed"])
