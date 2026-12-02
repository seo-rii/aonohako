from fractions import Fraction
from unittest import TestCase

from score import summarize


class GateTests(TestCase):
    @staticmethod
    def case(predicted, reference=100, valid=True):
        return dict(gce_ns=reference, valid=valid, estimates={} if predicted is None else {"primary": Fraction(predicted).as_integer_ratio()})

    def test_inclusive_endpoints(self):
        cases = {"low": self.case(70), "high": self.case(130)}
        actual = summarize(cases, "primary")
        self.assertTrue(actual["qualifies"])
        self.assertEqual(actual["passed"], 2)

    def test_unrounded_fraction_outside_upper_limit(self):
        almost = Fraction(130000000001, 1000000000)
        actual = summarize({"outside": self.case(almost)}, "primary")
        self.assertFalse(actual["qualifies"])
        self.assertEqual(actual["misses"], ["outside"])

    def test_missing_reference_and_decision_count_as_failures(self):
        cases = {"result": self.case(110), "no-sdk": self.case(None), "bad-reference": self.case(100, valid=False)}
        actual = summarize(cases, "primary")
        self.assertFalse(actual["qualifies"])
        self.assertEqual((actual["passed"], actual["total"]), (1, 3))
        self.assertEqual(set(actual["unavailable"]), {"no-sdk", "bad-reference"})

    def test_one_miss_fails_whole_hundred(self):
        cases = {str(i): self.case(100) for i in range(99)}
        cases["last"] = self.case(69)
        actual = summarize(cases, "primary")
        self.assertFalse(actual["qualifies"])
        self.assertEqual((actual["passed"], actual["total"], actual["worst_case"]), (99, 100, "last"))
