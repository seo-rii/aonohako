import json
import unittest
from pathlib import Path
from collections import Counter
from fractions import Fraction

from analyze import PAGE_PRICE, analyze, launch_prices, offset_sensitivity


def receipt(*, rss_kb=40_000, system_ns=1_000_000):
    return {
        "wait_user_ns": 120,
        "rusage_baseline_user_ns": 20,
        "wait_system_ns": system_ns + 50,
        "rusage_baseline_system_ns": 50,
        "rusage_baseline_ns": 70,
        "wait_target_ns": system_ns + 100,
        "wait_minor_faults": 35,
        "minor_faults_baseline": 30,
        "wait_target_minor_faults": 5,
        "wait_max_rss_kb": rss_kb,
    }


class TargetFaultCreditTest(unittest.TestCase):
    def test_reference_and_candidate_reproduce_all_published_comparisons(self):
        folder = Path(__file__).resolve().parent
        actual = analyze(folder.parent)
        expected = json.loads((folder / "results.json").read_bytes())
        self.assertEqual(json.loads(json.dumps(actual)), expected)

    def test_only_target_faults_receive_credit(self):
        delta, counts = receipt(), Counter()
        (previous, candidate), baseline = launch_prices(delta, (1, 1), counts)
        self.assertEqual(baseline, 30)
        self.assertEqual(candidate - previous, PAGE_PRICE * baseline)
        self.assertEqual(counts["aligned_price_increased"], 1)

    def test_rss_bound_for_both_clocks(self):
        counts = Counter()
        (previous, candidate), _ = launch_prices(receipt(rss_kb=12), (1, 1), counts)
        self.assertEqual(previous, candidate)
        self.assertEqual(candidate, 1_000_100 - PAGE_PRICE * 3)
        self.assertEqual(counts["target_faults_rss_strictly_caps"], 1)

    def test_zero_system_cost_leaves_user_cost_untouched(self):
        counts = Counter()
        (previous, candidate), _ = launch_prices(receipt(system_ns=100), (1, 1), counts)
        self.assertEqual((previous, candidate), (100, 100))
        self.assertEqual(counts["target_faults_zero_remaining_system"], 1)

    def test_require_coherent_target_fault_delta(self):
        for missing in [True, False]:
            with self.subTest(missing=missing):
                sample = receipt()
                if missing:
                    del sample["wait_target_minor_faults"]
                else:
                    sample["wait_target_minor_faults"] += 1
                with self.assertRaises(ValueError):
                    launch_prices(sample, (1, 1), Counter())

    def test_sensitivity_identifies_conflicting_witnesses(self):
        rows = {
            "short": {"gce_ns": 10, "model": {"ns": [1, 1]}},
            "long": {"gce_ns": 100, "model": {"ns": [140, 1]}},
        }
        result = offset_sensitivity(rows, "model")
        self.assertFalse(result["feasible"])
        self.assertEqual(Fraction(*result["lower_ns"]), 6)
        self.assertEqual(Fraction(*result["upper_ns"]), -10)
        self.assertEqual((result["lower_case"], result["upper_case"]), ("short", "long"))


if __name__ == "__main__":
    unittest.main()
