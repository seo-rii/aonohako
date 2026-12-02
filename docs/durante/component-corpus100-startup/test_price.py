import unittest
from fractions import Fraction

from price import observed_boot, price


class StartupTests(unittest.TestCase):
    def test_worker_identity_and_order(self):
        p = {i: {"js-rank-short": [i + 1] * 3, "js-walk-short": [4, 7, 6]} for i in range(5)}
        self.assertEqual(observed_boot(p, "js"), 4)
        p[1]["js-rank-short"] = [1, 0, 8]
        with self.assertRaises(ValueError):
            observed_boot(p, "js")
        with self.assertRaises(ValueError):
            observed_boot({}, "js")

    def test_short_and_long_startup_share(self):
        a, b, m = 17, 23, 8
        native = price(20, a, b, m, "CPP20", None)
        self.assertEqual(native, price(400, a, b, m, "RUST2024", None))
        self.assertEqual(price(20, a, b, m, "JAVA21", 40), native / 2 + Fraction(32903500, 4))
        self.assertEqual(price(40, a, b, m, "JAVA21", 20), 3 * native / 4 + Fraction(32903500, 2))

    def test_incomplete_control(self):
        with self.assertRaises(ValueError):
            price(30, 1, 1, 1, "JAVA21", None)
        with self.assertRaises(ValueError):
            price(30, 1, 1, 1, "CPP20", 7)
