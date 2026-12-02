from fractions import Fraction
import unittest

import score


def panel():
    order = sorted(score.CASES)
    return dict(case_order_by_cohort={"a": order, "b": list(reversed(order))}, tolerance_percent=30)


def fixed(first):
    return {cohort: {case: {slot: [Fraction(first)] * score.SAMPLES for slot in score.SLOTS}
                     for case in score.CASES}
            for cohort in score.COHORTS}


class RepeatCountTest(unittest.TestCase):
    def setUp(self):
        self.reference = {case: [100] * score.NATIVE_REPEATS for case in score.CASES}

    def test_both_cohorts_and_smallest_passing_prefix(self):
        samples = fixed(130)
        case = next(iter(score.CASES))
        for vector in samples["b"][case].values():
            vector[:] = [Fraction(v) for v in (131, 134, 122, 90, 105, 132, 127, 10_000, 1)]
        scored = score.compare(panel(), samples, self.reference)
        self.assertEqual(scored["selected_smallest_count"], 5)
        self.assertEqual(scored["counts"]["3"]["passing"], 23)
        self.assertEqual(scored["counts"]["5"]["passing"], 24)
        self.assertEqual(scored["actual_target_launches"], 1080)
        self.assertEqual(scored["counts"]["7"]["scored_receipts"], 840)
        self.assertEqual(scored["stock_verdict_blocks"], 72)
        newest = scored["cohorts"]["b"]["cases"][case]["candidates"]
        self.assertEqual(newest["3"]["estimate_ns"], (131, 1))
        self.assertEqual(newest["5"]["estimate_ns"], (122, 1))
        self.assertEqual(newest["7"]["estimate_ns"], (127, 1))

    def test_excludes_last_two_and_uses_second_of_five(self):
        complete = fixed(100)
        case = next(iter(score.CASES))
        for slot in score.SLOTS:
            complete["a"][case][slot] = [Fraction(90 + 10 * slot)] * score.SAMPLES
        baseline = score.compare(panel(), complete, self.reference)
        for case_receipts in complete["a"].values():
            for backing in case_receipts.values():
                backing[-2:] = [Fraction(5000), Fraction(5000)]
        changed = score.compare(panel(), complete, self.reference)
        self.assertEqual(baseline, changed)
        self.assertEqual(changed["cohorts"]["a"]["cases"][case]["candidates"]["3"]["estimate_ns"], (100, 1))

    def test_inclusive_median_gate_and_separate_native_repeat_sensitivity(self):
        self.reference[next(iter(score.CASES))][0] = 96
        result = score.compare(panel(), fixed(130), self.reference)
        self.assertEqual(result["selected_smallest_count"], 3)
        self.assertEqual(result["counts"]["3"]["minimum_tolerance_margin_percentage_points"], 0)
        self.assertEqual(result["counts"]["3"]["robust_against_each_native_repeat"], 22)
        fail = score.compare(panel(), fixed(131), self.reference)
        self.assertIsNone(fail["selected_smallest_count"])

    def test_missing_samples_or_cohorts_rejected(self):
        samples = fixed(100)
        case = next(iter(score.CASES))
        samples["a"][case][0].pop()
        with self.assertRaisesRegex(ValueError, "nine"):
            score.compare(panel(), samples, self.reference)
        del samples["b"]
        with self.assertRaisesRegex(ValueError, "both"):
            score.compare(panel(), samples, self.reference)


if __name__ == "__main__":
    unittest.main()
