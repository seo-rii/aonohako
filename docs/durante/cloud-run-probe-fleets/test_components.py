from fractions import Fraction
import unittest

from cpu_components import fit


class UserSystemPrices(unittest.TestCase):
    def test_collinear_controls_with_perfect_scalar_keep_both_prices(self):
        cases = [[(4000,1000)]*3,[(8000,2000)]*3]
        self.assertEqual(fit(cases,[7500,15000],Fraction(3,2)),(Fraction(3,2),Fraction(3,2)))

    def test_learning_separate_components_preserves_nonnegative_unit_prices(self):
        probes = [[(90,10)]*3,[(30,70)]*3]*12
        a,b = fit(probes,[120,65]*12,Fraction(1))
        self.assertGreater(a,1)
        self.assertTrue(0 <= b < 1)
