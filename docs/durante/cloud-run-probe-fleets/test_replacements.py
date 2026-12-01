from fractions import Fraction
from itertools import combinations
import unittest

from replacements import fleets, score, trimmed_mean


class Replacements(unittest.TestCase):
    def test_all_and_only_one_worker_replacements(self):
        for count in (5, 7):
            with self.subTest(count=count):
                baseline, *changes = fleets(count)
                self.assertEqual(baseline, (None, None, tuple(range(count))))
                expected = {slots for slots in combinations(range(12), count)
                            if len(set(baseline[2]).difference(slots)) == 1}
                self.assertEqual(len(changes), 35)
                self.assertEqual({slots for _, _, slots in changes}, expected)
                for removed, added, slots in changes:
                    self.assertEqual(set(baseline[2]) - set(slots), {removed})
                    self.assertEqual(set(slots) - set(baseline[2]), {added})

    def test_trimmed_mean_preserves_middle_three_fractional_values(self):
        self.assertEqual(trimmed_mean([100, 4, Fraction(1, 2), 2, 1]), Fraction(7, 3))
        with self.assertRaises(ValueError):
            trimmed_mean([1, 2, 3])

    def test_exact_threshold_and_worst_signed_error(self):
        observed = {"low": [Fraction(70)] * 12, "high": [Fraction(130)] * 12,
                    "shift": [Fraction(i) for i in (50, 50, 70, 100, 100, 50, 50, 50, 50, 50, 50, 50)]}
        result = score(5, observed, dict.fromkeys(observed, 100), dict.fromkeys(observed, "test"))
        self.assertEqual(result["baseline"]["within_30"], 3)
        replaced = result["replacements"]
        self.assertEqual((replaced["all_cases_pass"], replaced["within_30"]), (14, 84))
        self.assertEqual(replaced["missed_cases"]["shift"]["fleets"], 21)
        self.assertEqual((replaced["over_30"], replaced["under_minus_30"]), (0, 21))
        self.assertEqual(replaced["worst"]["relative_error"], -0.5)
        self.assertEqual(replaced["worst"]["estimate_ns"], [50, 1])
