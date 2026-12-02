from fractions import Fraction
import unittest

import score


class ComparisonTest(unittest.TestCase):
    def setUp(self):
        self.names = [f"case-{n}" for n in range(32)]
        self.reg = dict(case_order=self.names, absolute_error_limit_percent=30)
        self.native = dict(medians={name: {"cpu_ns": 100} for name in self.names}, rows=224)
        self.cloud = [dict(case=name, status="Accepted", within_limit=True, launches=15, restarts=0,
                           scales=[1] * 5, reference_cpu_ns=[100, 1]) for name in self.names]

    def test_inclusive_threshold_stays_exact(self):
        for pair in ([70, 1], [130, 1]):
            self.cloud[0]["reference_cpu_ns"] = pair
            self.assertTrue(score.evaluate(self.reg, self.cloud, self.native)["qualification"])
        self.cloud[0]["reference_cpu_ns"] = Fraction(130_000_001, 1_000_000).as_integer_ratio()
        report = score.evaluate(self.reg, self.cloud, self.native)
        self.assertFalse(report["qualification"])
        self.assertEqual(report["passed"], 31)

    def test_rejects_worker_replacement_and_incomplete_native(self):
        self.cloud[8]["restarts"] = 1
        with self.assertRaisesRegex(ValueError, "invalid fleet decision"):
            score.evaluate(self.reg, self.cloud, self.native)
        self.cloud[8]["restarts"] = 0
        self.native["rows"] -= 1
        with self.assertRaisesRegex(ValueError, "incomplete sandbox receipts"):
            score.evaluate(self.reg, self.cloud, self.native)
