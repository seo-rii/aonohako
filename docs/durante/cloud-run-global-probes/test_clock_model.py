from fractions import Fraction
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from clock_model import Calibration, calibrate, estimate

HERE = Path(__file__).resolve().parent


class ClockModelTest(unittest.TestCase):
    def setUp(self):
        self.reference = [[n] * 7 for n in range(10, 250, 10)]
        self.workers = [[[n * (s + 2)] * 3 for n in range(10, 250, 10)] for s in range(12)]

    def test_global_ratio_and_ties_are_exact(self):
        profiles = calibrate(self.reference, self.workers)
        self.assertEqual([w.slot for w in profiles], list(range(12)))
        self.assertEqual([w.scale for w in profiles], [Fraction(1, s + 2) for s in range(12)])
        self.assertTrue(all(w.dispersion == 1 for w in profiles))
        work = {w.slot: [(w.slot + 2) * 123, 1, 10**18] for w in profiles}
        for count in (3, 5, 12):
            with self.subTest(count=count):
                self.assertEqual(estimate(tuple(reversed(profiles)), work, count), 123)

    def test_medians_rank_dispersion_before_new_workload_is_seen(self):
        # The 12/12 split gives the same scale as slot 1, but worse dispersion.
        self.reference = [[24] * 7 for _ in range(24)]
        self.workers[0] = [[12] * 3] * 12 + [[24] * 3] * 12
        self.workers[1:] = [[([16] * 3) for _ in range(24)] for _ in range(11)]
        profiles = calibrate(self.reference, self.workers)
        self.assertEqual(profiles[-1], Calibration(0, Fraction(3, 2), Fraction(2)))
        self.assertEqual([w.slot for w in profiles[:5]], [1, 2, 3, 4, 5])
        cases = {s: [1, 7, 100] for s in range(1, 6)}
        self.assertEqual(estimate(profiles, cases), Fraction(21, 2))

    def test_bad_batches_cannot_substitute_for_a_selected_worker(self):
        profiles = calibrate(self.reference, self.workers)
        for invalid in ([], [1, 2], [1, True, 2], [1, 0, 3], [1, 2.0, 3]):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                estimate(profiles, dict.fromkeys(range(5), invalid))
        with self.assertRaises(ValueError):
            estimate(profiles, dict.fromkeys(range(1, 12), [1, 2, 3]))
        with self.assertRaises(ValueError):
            calibrate(self.reference[:-1], self.workers)
        with self.assertRaises(ValueError):
            calibrate(self.reference, self.workers[:-1])
        with self.assertRaises(ValueError):
            estimate([profiles[0]] * 12, dict.fromkeys(range(5), [1, 2, 3]))

    def test_cli_rounds_only_after_the_fleet_median(self):
        with tempfile.TemporaryDirectory() as scratch:
            d = Path(scratch)
            (d / "boot.json").write_text(json.dumps(dict(reference=self.reference, workers=self.workers)))
            cli = [sys.executable, "-B", str(HERE / "clock_model.py")]
            profile = subprocess.check_output([*cli, "calibrate", d / "boot.json"])
            (d / "profile.json").write_bytes(profile)
            batches = {s: [3 * (s + 2) // 2] * 3 for s in range(5)}
            (d / "samples.json").write_text(json.dumps(batches))
            report = json.loads(subprocess.check_output([*cli, "estimate", d / "profile.json", d / "samples.json"]))
            self.assertEqual(report, {"worker_count": 5, "exact_ns": [3, 2], "cpu_ns": 2})


if __name__ == "__main__":
    unittest.main()
