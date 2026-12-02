import unittest
from fractions import Fraction

from price import estimate


class RankPriceTests(unittest.TestCase):
    def test_independent_order_statistics_and_exact_arithmetic(self):
        raw = [8, 2, 14, 10, 6]
        aligned = [2, 7, 11, 3, 4]
        expected = 337765 + Fraction(362129 * 6 + 227256 * 3 + 288198 * 4, 1000000)
        self.assertEqual(estimate(raw, aligned), expected)
        self.assertEqual(estimate(raw[::-1], aligned[::-1]), expected)

    def test_missing_member(self):
        with self.assertRaises(ValueError):
            estimate([1] * 4, [1] * 5)
