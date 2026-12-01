import unittest

from replay import coverage, validate_nursery


class StandardEnvironmentTest(unittest.TestCase):
    def test_observed_setting_required(self):
        observed = dict(nursery_bytes={"default": 8 << 20, "off": 4 << 20}, inherited_nursery_env=None, policy_supported=True)
        self.assertEqual(validate_nursery(observed)["default"], 8 << 20)
        observed["nursery_bytes"]["off"] = 8 << 20
        with self.assertRaisesRegex(ValueError, "nursery"):
            validate_nursery(observed)

    def test_ordinary_reference_has_no_override(self):
        with self.assertRaisesRegex(ValueError, "override"):
            validate_nursery(dict(nursery_bytes={"default": 4 << 20, "off": 4 << 20},
                                  inherited_nursery_env="4M", policy_supported=True))

    def test_exact_band_and_subset_denominator(self):
        rows = {k: dict(estimate_ns=[n, 10], reference_ns=10) for k, n in
                [("low", 70), ("high", 130), ("below", 69), ("above", 131)]}
        self.assertEqual(coverage(rows, ["low", "high"])["within_30"], 2)
        self.assertEqual(coverage(rows, list(rows))["within_30"], 2)
        self.assertEqual(coverage(rows, ["below", "above"])["within_30"], 0)


if __name__ == "__main__":
    unittest.main()
