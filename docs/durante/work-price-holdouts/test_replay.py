from fractions import Fraction
from itertools import combinations_with_replacement
from unittest import TestCase

from replay import Row, decide, native_verdict, zero_error_ceiling


class WorkPriceTests(TestCase):
    def test_equality_and_one_work_unit_on_each_side(self):
        prices = (Fraction(1), Fraction(2))
        self.assertEqual(decide(prices, 500_000, 1), "AC")
        self.assertEqual(decide(prices, 500_001, 1), "defer")
        self.assertEqual(decide(prices, 1_000_000, 1), "defer")
        self.assertEqual(decide(prices, 1_000_001, 1), "TLE")

    def test_reject_sampled_normalized_and_non_cpu_timeout(self):
        base = dict(status="Accepted", verdict_source="stdout", cpu_time_ns=1_000_000)
        self.assertEqual(native_verdict(base, 1), "AC")
        for field in ("cpu_time_sampling", "cpu_time_normalization"):
            with self.assertRaises(ValueError):
                native_verdict({**base, field: {}}, 1)
        stopped = dict(status="Time Limit Exceeded", verdict_source="cpu_time_final", cpu_time_ns=1_000_001)
        self.assertEqual(native_verdict(stopped, 1), "TLE")
        with self.assertRaises(ValueError):
            native_verdict({**stopped, "verdict_source": "wall_time"}, 1)

    def test_ceiling_against_exhaustive_prices_and_strict_ties(self):
        for samples in [
            [[(4, "AC")], [(1, "TLE")]],
            [[(1, "AC")], [(2, "TLE")], [(3, "AC")], [(4, "AC")]],
            [[(2, "AC")], [(2, "TLE")]],
            [[(1, "TLE")], [(3, "AC")], [(2, "AC"), (4, "TLE")]],
        ]:
            groups = []
            for i, values in enumerate(samples):
                groups.append([Row("study", "boot", "", i, "", "", 0, "", "", "", False,
                                   limit, 0, 1_000_000, verdict) for limit, verdict in values])
            ceiling = zero_error_ceiling(groups)
            actual = sum(n for k, n in ceiling["requests"].items() if k.startswith("correct_"))
            optimum = 0
            # Breakpoints here are integers 1..4. Midpoints and the two extremes
            # exhaust all equivalent classifications of these finite observations.
            for prices in combinations_with_replacement([Fraction(i, 2) for i in range(11)], 2):
                issued = 0
                valid = True
                for group in groups:
                    mixed = len({r.verdict for r in group}) > 1
                    for row in group:
                        choice = decide(prices, row.work, row.limit_ms)
                        if choice != "defer":
                            valid &= not mixed and choice == row.verdict
                            issued += 1
                if valid:
                    optimum = max(optimum, issued)
            self.assertEqual(actual, optimum)
