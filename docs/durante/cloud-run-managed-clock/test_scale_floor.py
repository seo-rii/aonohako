from fractions import Fraction
import unittest

from score import common_scale_floor


class CommonMultiplierTest(unittest.TestCase):
    def test_same_program_on_two_hosts_can_exclude_every_single_scale(self):
        rows = [dict(case="x", fleet=[label], cpu_ns=cpu, reference_ns=100)
                for label, cpu in (("a", 40), ("b", 100), ("c", 120))]
        bound = common_scale_floor(rows)
        self.assertEqual(bound["minimum_worst_error"], 0.5)
        self.assertEqual([bound[k]["fleet"] for k in ("lower_ratio", "upper_ratio")], [["a"], ["c"]])

    def test_constant_ratio_has_zero_error_after_rescaling(self):
        rows = [dict(case="x", fleet=["a"], cpu_ns=Fraction(240, 7), reference_ns=12)]
        self.assertEqual(common_scale_floor(rows)["minimum_worst_error"], 0)
