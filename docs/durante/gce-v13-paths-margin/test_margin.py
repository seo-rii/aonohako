from fractions import Fraction
import unittest

from margin import fit
from verify_margin import mixed_cells


class MarginTests(unittest.TestCase):
    def test_discount_covers_cross_counts_and_within_cell_variation(self):
        samples = {"first": ([9,10,10,10,10,10], [9,10,10,10,10,10]),
                   "second": ([4]*6, [7]*6)}
        low, high, spread = fit(samples, "3/5", "1")
        self.assertEqual(spread, Fraction(10,9))
        self.assertLessEqual(low, Fraction(4,7)/spread)
        self.assertLess(Fraction(4,7)/spread-low, Fraction(1, 1_000_000))
        self.assertGreaterEqual(high, Fraction(10,9)*spread)
        self.assertLess(high-Fraction(10,9)*spread, Fraction(1, 1_000_000))

    def test_incomplete_calibration_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "six positive"):
            fit({"short": ([1,2],[3,4])}, "1/3", "2")

    def test_cross_boot_mixed_cell_tracks_any_direct_issue(self):
        def row(status, route):
            return {"cell":[0,"42","radix",15], "requests":{"native":{"receipt":{"status":status}}}, "route":route}
        runs = [row("Accepted", "accepted")] * 3 + [row("Time Limit Exceeded", "fallback")] * 3
        self.assertEqual(mixed_cells(runs, 6)[0]["routes"], {"accepted":3, "fallback":3})
        with self.assertRaisesRegex(ValueError, "missing native replicate"):
            mixed_cells(runs[:-1], 6)


if __name__ == "__main__":
    unittest.main()
