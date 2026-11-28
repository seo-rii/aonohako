from fractions import Fraction
import unittest

import replay


class TransferTests(unittest.TestCase):
    def test_reference_also_pays_store_price(self):
        p = replay.fitted_price(Fraction(2), 7, 12, 3, 10)
        self.assertEqual(p, Fraction(1,2))
        self.assertEqual((12+10*p)/(7+3*p), 2)

    def test_unidentifiable_or_nonpositive_price(self):
        for w,r in [(14,6),(15,10),(14,10)]:
            with self.assertRaises(ValueError):
                replay.fitted_price(Fraction(2), 7, w, 3, r)
