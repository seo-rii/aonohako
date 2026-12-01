import unittest

from replay_live import AC, TLE, WA, pair_middle_controls


class ControlTest(unittest.TestCase):
    def test_middle_control_matches_rep_and_uses_inclusive_deadline(self):
        cases = [dict(limit_ms=80, solver="incorrect", correct=False)]
        runs = {
            ("incorrect", 2000): [dict(rep=1, cpu_ns=80_000_001, status=WA),
                                  dict(rep=0, cpu_ns=80_000_000, status=WA)],
            ("incorrect", 80): [dict(rep=0, status=AC), dict(rep=1, status=TLE)],
        }
        result = pair_middle_controls(cases, runs)
        self.assertEqual((result["compared"], result["agreements"]), (2, 1))
        self.assertEqual(result["disagreements"][0]["rep"], 0)
        self.assertEqual(result["disagreements"][0]["expected"], WA)
