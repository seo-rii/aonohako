import json
from collections import Counter
import runpy
import unittest

from prepare_inversions import HERE, derive, original, spec
from replay_inversions import AC, TLE, WA, check_target, export, registered, wrong_answer


class InversionTests(unittest.TestCase):
    def test_strict_answer_and_actual_incorrect_value(self):
        data = runpy.run_path(str(HERE.parent / "gce-qualified-judge" / "corpus.py"))
        case = original()["cases"]["original-fast"]
        batches, width, alphabet, seed = map(int, case["stdin"].split())
        result = data["inversions"](batches, width, alphabet, seed)
        random = data["numbers"](seed)
        ties = 0
        for _ in range(batches):
            count = Counter(next(random) % alphabet for _ in range(width))
            ties += sum(n * (n - 1) // 2 for n in count.values())
        self.assertEqual(case["expected_stdout"], f"{result}\n")
        self.assertEqual(wrong_answer(), f"{result + ties}\n")
        self.assertEqual(ties, 294710)

    def test_scope_and_every_ordinary_request(self):
        plan, reg, _ = registered()
        _, _, old, new = derive()
        for role in ("worker", "controller"):
            configs = [json.loads(x[role]) for x in (old, new)]
            left, right = [json.loads(c.pop("AONOHAKO_DURANTE_JUDGE_CASES")) for c in configs]
            self.assertEqual(configs[0], configs[1])
            self.assertEqual(left, dict(right, cases=right["cases"][:-1]))
            expected = dict(left["cases"][-1], problem_id="inversions", time_ms=203, stdin_sha256=spec()["original_input_sha256"])
            self.assertEqual(right["cases"][-1], expected)
            self.assertEqual(expected.get("confirm_completed_cpu"), True if role == "controller" else None)
        self.assertEqual(reg["expected_rows"], {".": 225})
        self.assertEqual(len(reg["request_sha256"]), len(set(reg["request_sha256"].values())))
        self.assertEqual(len(plan["protocol"]["cells"]), 25)

    def test_unconfirmed_repair_and_withheld_exports(self):
        def sample(route, result):
            return dict(route=route, version=1 if route == "confirmed" else None, virtual_ns=None,
                        verdict=result, final_cpu_ns=1, first_cpu_ns=None)
        def series(status, route):
            return [dict(native=sample("native", status), baseline=sample("native", status),
                         candidate=sample(route, status)) for _ in range(3)]
        s = spec()
        for solver, status, route in (("slow", TLE, "confirmed"), ("wrong", WA, "direct"),
                                      ("hybrid512", AC, "confirmed"), ("radix", AC, "confirmed"),
                                      ("radix-ties", WA, "direct")):
            self.assertEqual(check_target(solver, series(status, route), s)[1], [])
        self.assertTrue(check_target("hybrid512", series(AC, "direct"), s)[1])
        self.assertTrue(check_target("radix", series(WA, "confirmed"), s)[1])
        with self.assertRaises((ValueError, AssertionError, RuntimeError, SystemExit)):
            export(dict(passes=False), {"worker": b"unqualified"}, "worker")
