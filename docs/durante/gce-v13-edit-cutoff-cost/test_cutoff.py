from fractions import Fraction
import unittest

from replay import AC, TLE, WA, decision, price_for


def completed(status, work):
    return dict(status=status, work_measurement_execution=dict(state="complete", termination_source="stdout", output_matches=status==AC),
                work_measurement=dict(complete=True, instructions=work, rep_bytes=0))


class OnlinePriceTest(unittest.TestCase):
    def test_upper_crossing_always_needs_native(self):
        for cause in ("durante_work_clock", "durante_work_clock_final"):
            receipt = dict(status=TLE, work_measurement_execution=dict(termination_source=cause))
            self.assertEqual(decision(receipt, "upper", "1/3", 1), "fallback")
            self.assertEqual(decision(receipt, "lower", "1/3", 1), "timed_out")

    def test_exact_output_cutoff(self):
        for price in ("lower", "upper"):
            for status, verdict in ((AC, "accepted"), (WA, "wrong_answer")):
                self.assertEqual(decision(completed(status, 3_000_000), price, Fraction(1,3), 1), verdict)
                self.assertEqual(decision(completed(status, 3_000_001), price, Fraction(1,3), 1), "fallback")

    def test_selection_precedes_execution(self):
        p = dict(inputs={"new":{"limits_ms":[9,15,23,46]}}, protocol={"factors":["3/4","5/4","2","4"]},
                 early_factors=["5/4","2"])
        self.assertEqual([price_for(p,"adaptive","new",v) for v in (9,15,23,46)], ["lower","upper","upper","lower"])
        self.assertTrue(all(price_for(p,"baseline","new",v) == "lower" for v in (9,15,23,46)))


if __name__ == "__main__":
    unittest.main()
