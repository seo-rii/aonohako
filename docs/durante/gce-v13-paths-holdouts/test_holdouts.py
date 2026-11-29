import unittest
from collections import Counter
from fractions import Fraction

from holdouts import deadlines
from replay_holdouts import solver_passes


class HoldoutContract(unittest.TestCase):
    def test_grid_includes_native_and_both_clock_boundaries(self):
        refs = {"solver": {"native_ns": 4_000_000, "work": 6_000_000}}
        self.assertEqual(deadlines(refs, Fraction(1), Fraction(1), Fraction(2)),
                         [1, 3, 4, 5, 6, 7, 11, 12, 13, 24])
        # Native rounds to nearest; both work-price centers round upward.
        refs = {"solver": {"native_ns": 2_400_000, "work": 8_000_001}}
        self.assertEqual(deadlines(refs, Fraction(1), Fraction(1), Fraction(2)),
                         [1, 2, 3, 8, 9, 10, 16, 17, 18, 34])

    def test_per_solver_gate(self):
        passing = dict(direct_fraction="1/4", direct_errors=0, meter_outcomes=Counter(correct_ac=1),
                       inflight_direct_timeouts=1, cells=Counter())
        self.assertTrue(solver_passes(passing))
        for change in (dict(direct_fraction="24/100"), dict(direct_errors=1), dict(meter_outcomes=Counter()),
                       dict(inflight_direct_timeouts=0), dict(cells=Counter(mixed_route=1))):
            with self.subTest(change=change):
                self.assertFalse(solver_passes({**passing, **change}))
