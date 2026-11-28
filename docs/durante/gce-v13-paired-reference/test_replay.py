from fractions import Fraction
import unittest

import replay


class ReferencePairTests(unittest.TestCase):
    def test_fractional_limit_rounded_once(self):
        deadline = replay.guest["deadline"]
        self.assertEqual(deadline("3/2", [2_100_000, 2_200_000, 6_000_000], 3000), 4)
        self.assertEqual(deadline("1", [2_000_000] * 3, 3000), 2)
        self.assertEqual(deadline("ample", [], 3000), 3000)

    def test_disagreement_and_mixed_cells(self):
        classify = replay.outcome
        self.assertEqual(classify([True] * 3, [False] * 3), "false_timeout")
        self.assertEqual(classify([False] * 3, [True] * 3), "false_accept")
        self.assertEqual(classify([True, False], [True] * 2), "native_mixed")
        self.assertEqual(classify([False] * 2, [True, False]), "prediction_mixed")

    def test_calibration_uses_only_before_controls(self):
        plan = {"protocol": {"problems": {"p": {"solvers": ["r", "s"]}}, "sizes": [10], "factors": ["1"], "ample_ms": 3000}}
        def runs(time, score, accepted=True):
            return [{"native_ns":time, "estimate_ns":score, "native_ac":accepted}] * 3
        samples = {(("p", 10), "r", "before", "ample"): runs(1_000_000, 2_000_000),
                   (("p", 10), "r", "after", "ample"): runs(10_000_000, 2_000_000),
                   (("p", 10), "s", "alternatives", "ample"): runs(1_200_000, 2_000_000),
                   (("p", 10), "s", "alternatives", "1"): runs(1_050_000, 2_000_000, False)}
        result = replay.evaluate(plan, samples)
        self.assertEqual(Fraction(result["by_size"]["10"]["anchored"]), Fraction(1, 6))
        self.assertEqual(result["counts"]["anchored"]["false_accept"], 1)
        self.assertFalse(result["passes"])

        samples[(("p", 10), "s", "alternatives", "1")][-1] = runs(1_050_000, 2_000_001, False)[0]
        mixed = replay.evaluate(plan, samples)
        self.assertEqual(mixed["counts"]["anchored"]["prediction_mixed"], 1)
        self.assertEqual(mixed["new_incorrect_cells"], [["p", 10, "s", "1"]])
        self.assertFalse(mixed["passes"])
