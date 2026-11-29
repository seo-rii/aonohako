import unittest

from replay import AC, TLE, compare, registered


def trial(rep,native,source="durante_work_clock"):
    return dict(cell=[rep,"2750059","accumulator",17],route="timed_out",requests={
        "native":{"receipt":{"status":native,"cpu_time_ns":16_900_000 if native==AC else 17_100_000}},
        "clock":{"receipt":{"status":TLE,"cpu_time_ns":41_000_000,"work_measurement_execution":{"termination_source":source}}}})


class CutoffTests(unittest.TestCase):
    def test_real_mismatch_and_mixed_cell_are_separate(self):
        out=compare([trial(0,AC),trial(1,TLE)],2)["17"]
        self.assertEqual(out["actual_false_tle"],1)
        self.assertTrue(out["mixed_native"])
        self.assertFalse(out["unanimous_false_tle"])
        unanimous=compare([trial(0,AC),trial(1,AC)],2)["17"]
        self.assertTrue(unanimous["unanimous_false_tle"])
        terminal=compare([trial(0,AC),trial(1,AC,"durante_work_clock_final")],2)["17"]
        self.assertFalse(terminal["unanimous_false_tle"])

    def test_duplicate_or_missing_trial_rejected(self):
        for rows in ([trial(0,AC),trial(0,AC)],[trial(0,AC)]):
            with self.assertRaises(ValueError):
                compare(rows,2)

    def test_policy_stdin_and_elf_identical_to_source(self):
        plan,_,_=registered(None)
        self.assertEqual(list(plan["binaries"]),["accumulator"])
        self.assertEqual(plan["inputs"]["2750059"]["limits_ms"],[16,17,18,3000])
        self.assertEqual(plan["lower"],"12642000/182493679")


if __name__=="__main__":
    unittest.main()
