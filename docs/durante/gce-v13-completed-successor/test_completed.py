import copy
import unittest

from prepare_completed import HERE, case_index, derive, encode, environment, load
from replay_completed import REGISTRATION, scope
from replay_pilot import AC, TLE, WA, check_registration
from score_completed import completed_cpu, score


class CompletedCPUGates(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        reg = load(HERE / "registration.json")
        cls.plan, cls.parent = derive(reg["payload"]["bin/rolling"])
        cls.legacy = {}
        for k, ms, fast, slow, status in cls.plan["retained"]:
            cls.legacy[k, fast, ms, "correct"] = ("direct", AC)
            cls.legacy[k, fast, ms, "wrong"] = ("direct", WA)
            cls.legacy[k, slow, ms, "correct"] = ("confirmed", status)

    def setUp(self):
        self.data = {}
        for cell in map(tuple, self.plan["protocol"]["cells"]):
            k, solver, ms, mode = cell
            route, verdict = self.legacy.get(cell, ("direct", WA if mode == "wrong" else AC))
            if mode not in ("correct", "wrong"):
                route = "native"
            for boot in ("primary", "repeat"):
                for rep in range(3):
                    def row(kind, outcome, reason=None):
                        return dict(route=kind, verdict=outcome, confirmation=reason, estimated_time_ns=1200,
                                    work_counters=dict(instructions=49200, movs_bytes=0, stos_bytes=1984),
                                    first_cpu_ns=100_000_000 if kind == "confirmed" else None,
                                    final_cpu_ns=50_000_000, elapsed_ns=120_000_000)
                    reason = "virtual_clock" if route == "confirmed" else None
                    p = dict(native=row("native", verdict), baseline=row(route, verdict, reason),
                             candidate=row(route, verdict, reason))
                    if cell == ("permuted", "pointer", 96, "correct"):
                        p.update(native=row("native", TLE), candidate=row("confirmed", TLE, "completed_cpu"))
                    self.data[(boot, rep, *cell)] = p

    def test_registered_inputs_and_holdout_module_are_distinct(self):
        check_registration(HERE, REGISTRATION, None, self.plan, self.parent, generated_plan=encode(self.plan))
        cases = case_index(self.plan)
        self.assertEqual(cases, load(HERE / "cases.json"))
        self.assertEqual(len({cases[k]["stdin_sha256"] for k in self.plan["successor_keys"]}), 3)
        self.assertNotEqual(cases["holdout"]["stdout_sha256"], cases["permuted"]["stdout_sha256"])
        self.assertEqual(len(self.data) * 3, 972)

    def test_exact_configurations(self):
        import hashlib
        registration = load(HERE / "registration.json")
        for role, guarded in (("controller", True), ("worker", True), ("controller", False)):
            public = role == "controller"
            data = environment(self.plan, public, guarded)
            scope(self.plan, data, public, guarded)
            name = ("" if guarded else "baseline-") + role + "-env.json"
            self.assertEqual(hashlib.sha256(data).hexdigest(), registration["payload"][name])

    def test_baseline_failure_and_candidate_qualification_are_independent(self):
        result = score(self.plan, self.data)
        self.assertTrue(result["passes"])
        self.assertFalse(result["accuracy"]["baseline"]["passes"])
        self.assertTrue(result["accuracy"]["candidate"]["passes"])
        self.assertEqual(len(result["original_counterexample"]), 6)
        self.assertEqual(result["ample_pointer"]["primary"]["permuted"]["native_ample_cpu_ns"], [50_000_000] * 3)

    def test_confirming_for_the_wrong_reason_fails(self):
        self.data["primary", 1, "permuted", "pointer", 96, "correct"]["candidate"]["confirmation"] = "virtual_clock"
        self.assertFalse(score(self.plan, self.data)["passes"])

    def test_holdout_mixed_native_cannot_issue_direct(self):
        self.data["repeat", 0, "holdout", "rolling", 96, "correct"]["native"]["verdict"] = TLE
        self.assertFalse(score(self.plan, self.data)["passes"])

    def test_ample_native_results_must_be_complete(self):
        self.data["repeat", 0, "holdout", "pointer", 1000, "off-limit"]["native"]["verdict"] = TLE
        result = score(self.plan, self.data)
        self.assertFalse(result["passes"])
        self.assertIsNone(result["ample_pointer"]["repeat"]["holdout"]["native_median_ns"])

    def test_receipt_requires_raw_overrun_and_budget_compliance(self):
        model = self.plan["models"]["candidate"]
        sample = dict(version=2, reason="completed_cpu_exceeds_nominal", nominal_time_ns=96_000_000,
                      raw_cpu_time_ns=96_000_001, termination_source="stdout", measured_verdict=AC,
                      clock=dict(version=1, model_binding=model["binding"], metric="model_weighted_nanoseconds_v1",
                                 budget=96_000_000, state="observed",
                                 progress=dict(instructions=100_000_000, movs_bytes=0, stos_bytes=1984)))
        self.assertEqual(completed_cpu(sample, model, 96, 120000), 96_000_001)
        for key, value in (("raw_cpu_time_ns", 96_000_000), ("nominal_time_ns", 95_000_000)):
            with self.assertRaises(ValueError):
                completed_cpu(dict(sample, **{key: value}), model, 96, 120000)
        changed = copy.deepcopy(sample)
        changed["clock"]["progress"]["instructions"] = 300_000_000
        with self.assertRaises(ValueError):
            completed_cpu(changed, model, 96, 120000)


if __name__ == "__main__":
    unittest.main()
