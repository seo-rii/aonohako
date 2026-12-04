import unittest

from score import comparison, score


class ExpandedGateTest(unittest.TestCase):
    def test_short_absolute_boundary_and_fractional_miss(self):
        row = comparison(11_000_000, 1_000_000)
        self.assertTrue(row["passed"])
        self.assertTrue(row["within_absolute"])
        self.assertFalse(row["within_relative"])
        self.assertFalse(comparison([22_000_001, 2], 1_000_000)["passed"])
        self.assertTrue(comparison(10_000_000, 20_000_000)["within_absolute"])
        self.assertFalse(comparison(9_999_999, 20_000_000)["passed"])

    def test_relative_boundary_is_inclusive_in_either_direction(self):
        for estimate in (70_000_000, 130_000_000):
            row = comparison(estimate, 100_000_000)
            self.assertTrue(row["passed"])
            self.assertTrue(row["within_relative"])
            self.assertFalse(row["within_absolute"])
        for estimate in (69_999_999, 130_000_001):
            self.assertFalse(comparison(estimate, 100_000_000)["passed"])

    def test_missing_bad_and_mismatched_rows_stay_in_denominator(self):
        cases = [dict(case_id=k, language=language, request_sha256=k)
                 for k, language in [("a", "CPP20"), ("b", "CPP20"), ("c", "RUST2024"),
                                     ("d", "RUST2024"), ("e", "RUST2024")]]
        records = [
            dict(case_id="a", request_sha256="a", gce_samples_ns=[4_000_000] * 7, startup_valid=True,
                 startup_ns=[21_000_001, 2], ordinary_valid=False, ordinary_ns=4_000_000),
            dict(case_id="b", request_sha256="wrong", gce_samples_ns=[3] * 7, startup_valid=True, startup_ns=3),
            dict(case_id="d", request_sha256="d", gce_samples_ns=[3] * 6, startup_valid=True, startup_ns=3),
            dict(case_id="e", request_sha256="e", gce_samples_ns=[3] * 6 + [True], startup_valid=True, startup_ns=3),
        ]
        out = score(cases, records)
        self.assertEqual(out["summaries"]["all"]["startup"], dict(enrolled=5, available=1, passed=1,
                         absolute_only=1, within_absolute=1, within_relative=0))
        self.assertEqual(out["summaries"]["all"]["ordinary"]["passed"], 0)
        self.assertEqual(out["summaries"]["CPP20"]["startup"]["enrolled"], 2)
        self.assertEqual(out["summaries"]["RUST2024"]["startup"]["passed"], 0)

    def test_extra_or_duplicate_receipt_fails(self):
        case = dict(case_id="a", language="CPP20")
        for rows in ([dict(case_id="b")], [dict(case_id="a"), dict(case_id="a")]):
            with self.assertRaises(ValueError):
                score([case], rows)


if __name__ == "__main__":
    unittest.main()
