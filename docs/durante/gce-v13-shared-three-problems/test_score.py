import json
from pathlib import Path
import unittest

from score import AC, PHASES, WA, score

TLE = "Time Limit Exceeded"


class ThreeProblemGate(unittest.TestCase):
    def setUp(self):
        self.plan = json.loads((Path(__file__).resolve().parent / "plan.json").read_bytes())
        self.pairs = {}
        for boot in PHASES:
            for rep in range(self.plan["protocol"]["repetitions"]):
                for size, solver, ms, mode in self.plan["protocol"]["cells"]:
                    native = dict(verdict=WA if mode == "wrong" else AC, route="native",
                                  first_cpu_ns=None, final_cpu_ns=40, elapsed_ns=100)
                    candidate = dict(native, route="direct" if mode in ("correct", "wrong") else "native")
                    self.pairs[boot, rep, size, solver, ms, mode] = dict(native=native, candidate=candidate)

    def result(self):
        return score(self.plan, self.pairs)

    def test_all_seven_scopes_and_cost_denominators(self):
        r = self.result()
        self.assertTrue(r["passes"])
        self.assertEqual(len(r["cases"]), 7)
        self.assertEqual(len(r["routing_controls"]["cells"]), 11)
        for boot in PHASES:
            eligible, excluded, all_calls = r["boots"][boot], r["routing_controls"]["boots"][boot], r["all_boots"][boot]
            self.assertEqual((eligible["trials"], excluded["trials"], all_calls["trials"]), (147, 33, 180))
            self.assertEqual(all_calls["native_cpu_ns"], eligible["native_cpu_ns"] + excluded["native_cpu_ns"])

    def test_direct_wrong_answer_required_on_each_case_and_boot(self):
        for (boot, _, size, _, ms, mode), pair in self.pairs.items():
            if (boot, size, ms, mode) == ("repeat", "2130071", 14, "wrong"):
                pair["candidate"].update(route="confirmed", first_cpu_ns=10)
        r = self.result()
        self.assertFalse(r["passes"])
        self.assertEqual([(x["input"], x["limit_ms"]) for x in r["cases"] if not x["passes"]], [("2130071", 14)])

    def test_direct_correct_required_on_each_case_and_boot(self):
        for (boot, _, size, _, ms, mode), pair in self.pairs.items():
            if (boot, size, ms, mode) == ("primary", "2879", 33, "correct"):
                pair["candidate"].update(route="confirmed", first_cpu_ns=10)
        self.assertFalse(self.result()["passes"])

    def test_wrong_control_cannot_time_out_in_either_arm(self):
        key = next(k for k in self.pairs if k[0] == "repeat" and k[2] == "2130071" and k[-1] == "wrong")
        self.pairs[key]["candidate"].update(route="confirmed", verdict=TLE, first_cpu_ns=10)
        r = self.result()
        case = next(c for c in r["cases"] if c["input"] == "2130071")
        self.assertFalse(r["passes"])
        self.assertTrue(any("every measured and native trial" in f for f in case["failures"]))

    def test_mixed_native_allows_only_deferred_disagreements(self):
        cell = ("2130071", "accumulator", 14, "correct")
        self.pairs["repeat", 0, *cell]["native"]["verdict"] = TLE
        self.assertFalse(self.result()["passes"])
        for boot in PHASES:
            for rep in range(3):
                self.pairs[boot, rep, *cell]["candidate"].update(route="confirmed", first_cpu_ns=17)
        r = self.result()
        self.assertTrue(r["passes"])
        case = next(c for c in r["cases"] if c["input"] == "2130071")
        self.assertEqual((len(case["mixed_native"]), len(case["disagreements"])), (1, 1))
        self.assertEqual(r["boots"]["repeat"]["first_cpu_ns"], 51)

    def test_unanimous_native_requires_exact_confirmed_result(self):
        self.pairs["repeat", 0, "3610093", "amount-first", 48, "correct"]["candidate"].update(
            route="confirmed", verdict=TLE, first_cpu_ns=17)
        self.assertFalse(self.result()["passes"])

    def test_every_excluded_request_must_run_natively_and_accept(self):
        excluded = ["swap-graph", "swap-edit", "swap-coins", "unregistered", "off-limit"]
        for mode in excluded:
            key = next(k for k in self.pairs if k[0] == "repeat" and k[-1] == mode)
            for updates in (dict(route="direct"), dict(verdict=WA)):
                with self.subTest(mode=mode, updates=updates):
                    row = self.pairs[key]["candidate"]
                    original = row.copy()
                    row.update(updates)
                    r = self.result()
                    self.assertFalse(r["passes"] or r["routing_controls"]["passes"])
                    self.assertEqual(sum(len(c["failures"]) for c in r["routing_controls"]["cells"]), 1)
                    row.update(original)

    def test_refuses_missing_native_arm_or_registered_limit(self):
        key = next(iter(self.pairs))
        native = self.pairs[key].pop("native")
        with self.assertRaisesRegex(ValueError, "missing or extra"):
            self.result()
        self.pairs[key]["native"] = native
        self.plan["inputs"]["2879"]["limits_ms"].pop()
        with self.assertRaisesRegex(ValueError, "registered problems"):
            self.result()


if __name__ == "__main__":
    unittest.main()
