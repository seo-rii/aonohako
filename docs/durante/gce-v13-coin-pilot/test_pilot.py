import unittest

from prepare_coins import HERE, derive
from replay_coins import REGISTRATION_SHA256, check_registration, qualify_coins
from replay_pilot import AC, PHASES, TLE, WA


class CoinPilot(unittest.TestCase):
    def setUp(self):
        self.plan, parent = derive()
        check_registration(HERE, REGISTRATION_SHA256, None, self.plan, parent)
        self.pairs = {}
        for phase in PHASES:
            for rep in range(3):
                for cell in self.plan["protocol"]["cells"]:
                    size, solver, ms, mode = cell
                    candidate_route, status = {"correct": ("direct", AC), "wrong": ("direct", WA),
                                               "unregistered": ("native", AC), "tight": ("confirmed", TLE)}[mode]
                    self.pairs[(phase, rep, *cell)] = {
                        "candidate": dict(route=candidate_route, verdict=status, first_cpu_ns=2 if candidate_route == "confirmed" else None,
                                          final_cpu_ns=3, elapsed_ns=8),
                        "native": dict(route="native", verdict=status, first_cpu_ns=None, final_cpu_ns=3, elapsed_ns=8)}

    def test_registered_cpu_and_requests_include_independent_probes(self):
        result = qualify_coins(self.plan, self.pairs)
        self.assertEqual(len(result["boundary_probes"]), 5)
        for phase in PHASES:
            stats = result["whole_panel"][phase]
            self.assertEqual((stats["public_requests"], stats["target_executions"]), (126, 129))
            self.assertEqual(stats["candidate_cpu_ns"] - stats["native_control_cpu_ns"], 6)
        self.assertTrue(all(v["qualified"] for v in result["nominees"].values()))

    def test_requires_direct_wrong_answer_on_each_nominee_and_boot(self):
        for rep in range(3):
            trial = self.pairs["repeat", rep, "2130071", "residue", 14, "wrong"]
            trial["candidate"].update(route="confirmed", first_cpu_ns=2)
        result = qualify_coins(self.plan, self.pairs)
        self.assertFalse(result["nominees"]["2130071"]["qualified"])
        self.assertTrue(result["nominees"]["3610093"]["qualified"])

    def test_mixed_native_boundary_with_a_direct_decision_withholds_only_its_target(self):
        self.pairs["repeat", 0, "2130071", "accumulator", 13, "correct"]["native"]["verdict"] = TLE
        result = qualify_coins(self.plan, self.pairs)
        self.assertFalse(result["nominees"]["2130071"]["qualified"])
        self.assertTrue(result["nominees"]["3610093"]["qualified"])

    def test_native_repeats_can_disagree_when_boundary_controls_are_mixed(self):
        cell = ("3610093", "accumulator", 22, "correct")
        self.pairs["repeat", 0, *cell]["native"]["verdict"] = TLE
        for phase in PHASES:
            for rep in range(3):
                self.pairs[phase, rep, *cell]["candidate"].update(route="confirmed", first_cpu_ns=2)
        result = qualify_coins(self.plan, self.pairs)
        row = next(r for r in result["boundary_probes"] if tuple(r["cell"]) == cell)
        self.assertEqual(row["native_confirmation_disagreements"], 1)
        self.assertTrue(result["nominees"]["3610093"]["qualified"])


if __name__ == "__main__":
    unittest.main()
