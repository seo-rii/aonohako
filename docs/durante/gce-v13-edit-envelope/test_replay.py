import unittest
from fractions import Fraction

from replay import decide, empty_counts, intervals, qualifies, tally


def row(t, e):
    return dict(native_ac=True, native_ns=t, estimate_ns=e)


class IntervalDecisions(unittest.TestCase):
    def test_fast_and_slow_references_and_historical_expansion(self):
        fast = [row(10, 10), row(20, 10), row(17, 10)]
        slow = [row(66, 20), row(60, 20)]
        bounds = intervals(fast, slow, (Fraction(9, 10), Fraction(11, 10)))
        self.assertEqual(bounds["point"], (Fraction(17, 10),) * 2)
        self.assertEqual(bounds["dual"], (1, Fraction(33, 10)))
        self.assertEqual(bounds["expanded"], (Fraction(9, 10), Fraction(363, 100)))

    def test_inclusive_accept_and_strict_timeout(self):
        bounds = (Fraction(3, 2), Fraction(5, 2))
        self.assertEqual(decide(4, bounds, 10), "AC")
        self.assertEqual(decide(4, bounds, 6), "defer")
        self.assertEqual(decide(4, bounds, 5), "TLE")

    def test_mixed_native_or_partial_issue_still_counts_individual_error(self):
        scores = empty_counts()
        tally(["TLE", "AC", "AC"], ["AC", "defer", "defer"], scores)
        self.assertEqual(scores["cells"]["issued_on_native_mixed"], 1)
        self.assertEqual(scores["cells"]["mixed"], 1)
        self.assertEqual(scores["requests"]["wrong_AC"], 1)
        self.assertFalse(qualifies(scores))

    def test_deferral_on_all_mixed_native_requests_is_safe(self):
        scores = empty_counts()
        tally(["TLE", "AC", "AC"], ["defer"] * 3, scores)
        tally(["AC"] * 3, ["AC"] * 3, scores)
        tally(["TLE"] * 3, ["TLE"] * 3, scores)
        self.assertTrue(qualifies(scores))


if __name__ == "__main__":
    unittest.main()
