from fractions import Fraction as F
import unittest

from sensitivity import feasible


class MultiplierTest(unittest.TestCase):
    def test_equality_includes_both_endpoints(self):
        result = feasible({"low": F(7, 10), "middle": F(1), "high": F(13, 10)})
        self.assertTrue(result["feasible"])
        self.assertEqual(result["minimum_allowed"], result["maximum_allowed"])
        self.assertEqual(result["best_possible_worst_absolute_pct"], 30.0)

    def test_incompatible_extremes_and_invalid_zero(self):
        result = feasible({"a": F(1, 2), "b": F(1), "c": F(2)})
        self.assertEqual((result["feasible"], result["low_witness"], result["high_witness"]), (False, "a", "c"))
        self.assertEqual(result["best_possible_worst_absolute_pct"], 60.0)
        with self.assertRaises(ValueError):
            feasible({"zero": F(0)})
