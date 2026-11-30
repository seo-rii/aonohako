import unittest

from replay import TLE, first_verdict, repeat_native, replay


class PolicyComparisonTest(unittest.TestCase):
    def test_stopped_prefix_and_completed_verdict(self):
        base = {"clock": {"budget": 48_000_000}}
        stopped = dict(base, version=1, termination_source="durante_work_clock")
        rerun = dict(base, version=2, reason="completed_cpu_exceeds_nominal", measured_verdict="Wrong Answer",
                     nominal_time_ns=48_000_000)
        self.assertEqual(first_verdict({"status": "Accepted", "work_measurement_confirmation": stopped}, 48),
                         ("stopped_at_work_limit", TLE))
        self.assertEqual(first_verdict({"status": "Accepted", "work_measurement_confirmation": rerun}, 48),
                         ("completed_then_confirmed", "Wrong Answer"))
        with self.assertRaises(ValueError):
            first_verdict({"work_measurement_confirmation": stopped}, 27)

    def test_repeat_uses_only_first_native_result(self):
        self.assertTrue(repeat_native(dict(status=TLE, cpu_time_ns=1), 203))
        self.assertTrue(repeat_native(dict(status="Accepted", cpu_time_ns=90_000_000), 100))
        self.assertFalse(repeat_native(dict(status="Wrong Answer", cpu_time_ns=89_999_999), 100))

    def test_full_paired_population(self):
        out = replay()
        totals = out["overall"]
        self.assertEqual(totals["counts"]["paired_trials"], 180)
        self.assertEqual(totals["counts"]["distinct_cells"], 30)
        self.assertEqual(sum(totals["measured_routes"].values()), 180)
        self.assertEqual(sum(totals["native_verdicts"].values()), 180)
        self.assertEqual(totals["first_disagreements"], {TLE + " -> Accepted": 36})


if __name__ == "__main__":
    unittest.main()
