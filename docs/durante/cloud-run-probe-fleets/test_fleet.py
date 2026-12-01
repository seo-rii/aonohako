from fractions import Fraction
import unittest
from fleet_score import choose_joint


class FleetChoice(unittest.TestCase):
    def test_enrollment_breaks_exact_ties_without_target_values(self):
        raw = [[Fraction(17), Fraction(31)] for _ in range(12)]
        slots, worst, tied = choose_joint(raw, [17,31])
        self.assertEqual((slots,worst,tied), ((0,1,2,3,4), 0, 792))

    def test_median_can_offset_individual_worker_bias(self):
        raw = [[Fraction(x)] for x in [70,70,70,100,120,120,120]]
        slots,worst,_ = choose_joint(raw, [100])
        self.assertEqual((slots,worst), ((0,1,3,4,5), 0))
