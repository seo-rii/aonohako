import json
import unittest
from unittest.mock import patch

from replay_pilot import AC, AUTO, CONFIRM, PHASES, REGISTRY, TLE, WA, export_environment, first_attempt, qualify, registered


class GraphPilot(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan, _ = registered(None)

    def test_release_sources_require_no_git_history(self):
        with patch("subprocess.check_output", side_effect=AssertionError("unexpected Git lookup")):
            plan, _ = registered(None)
        self.assertEqual(plan, self.plan)

    def setUp(self):
        self.pairs = {}
        for phase in PHASES:
            for rep in range(3):
                for size, solver, ms, mode in self.plan["protocol"]["cells"]:
                    status = {"correct": AC, "wrong": WA, "unregistered": AC, "tight": TLE}[mode]
                    route = {"correct": "direct", "wrong": "direct", "unregistered": "native", "tight": "confirmed"}[mode]
                    self.pairs[phase, rep, size, solver, ms, mode] = dict(
                        native=dict(route="native", verdict=status, first_cpu_ns=None, final_cpu_ns=7),
                        candidate=dict(route=route, verdict=status, first_cpu_ns=10 if route == "confirmed" else None,
                                       final_cpu_ns=8),
                    )

    def test_mixed_solver_withholds_one_nominee(self):
        start = qualify(self.plan, self.pairs)
        self.assertTrue(all(v["qualified"] for v in start["nominees"].values()))
        self.assertEqual(start["boots"]["primary"]["public_requests"], 96)
        controls = start["boots"]["primary"]["candidate_control_outcomes"]
        self.assertEqual(controls, {"tight": {"confirmed": {TLE: 3}}, "wrong": {"direct": {WA: 6}},
                                    "unregistered": {"native": {AC: 3}}})
        self.assertEqual(start["nominees"]["26003"]["solvers"]["radix"]["candidate_outcomes"], {"direct": {AC: 6}})
        self.pairs["repeat", 2, "20011", "block8", 22, "correct"]["native"]["verdict"] = TLE
        result = qualify(self.plan, self.pairs)
        self.assertTrue(result["nominees"]["26003"]["qualified"])
        self.assertFalse(result["nominees"]["20011"]["qualified"])
        for phase in PHASES:
            for rep in range(3):
                self.pairs[phase, rep, "20011", "block8", 22, "correct"]["candidate"].update(route="confirmed", first_cpu_ns=10)
        result = qualify(self.plan, self.pairs)
        self.assertTrue(result["nominees"]["20011"]["qualified"])
        counts = result["nominees"]["20011"]["solvers"]["block8"]["native_confirmation_disagreements"]
        self.assertEqual(counts, {"repeat": 1})

    def test_native_disagreement_on_stable_solver_withholds_nominee(self):
        pair = self.pairs["repeat", 2, "26003", "ordered_set", 116, "correct"]
        pair["candidate"].update(route="confirmed", first_cpu_ns=10, verdict=TLE)
        result = qualify(self.plan, self.pairs)
        self.assertFalse(result["nominees"]["26003"]["qualified"])
        self.assertTrue(result["nominees"]["20011"]["qualified"])

    def test_missing_pair_and_failed_unregistered_control(self):
        key = ("repeat", 2, "20011", "radix", 22, "unregistered")
        self.pairs[key]["candidate"]["route"] = "direct"
        result = qualify(self.plan, self.pairs)
        self.assertFalse(any(v["qualified"] for v in result["nominees"].values()))
        del self.pairs[key]
        with self.assertRaises(ValueError):
            qualify(self.plan, self.pairs)

    def test_direct_wrong_answer_coverage_is_required_on_each_boot(self):
        for key, pair in self.pairs.items():
            if key[0] == "primary" and key[-1] == "wrong":
                pair["candidate"].update(route="confirmed", first_cpu_ns=100)
        result = qualify(self.plan, self.pairs)
        self.assertEqual(result["global_failures"], ["primary: no direct wrong answer"])

    def test_strict_weighted_crossing_rejects_equality_and_wrong_identity(self):
        model = dict(binding="registered", policy=dict(instruction_ns_numerator=2, rep_byte_ns_numerator=1, ns_denominator=3))
        clock = dict(version=1, model_binding="registered", state="observed", metric="model_weighted_nanoseconds_v1",
                     budget=1_000_000, progress=dict(instructions=1_499_999, movs_bytes=2, stos_bytes=1))
        receipt = dict(version=1, termination_source="durante_work_clock", clock=clock, raw_cpu_time_ns=55)
        self.assertEqual(first_attempt(receipt, model, 1, 100), 55)
        for field, value in (("model_binding", "different"), ("budget", 2), ("state", "unavailable"),
                             ("progress", dict(instructions=1_499_999, movs_bytes=2, stos_bytes=0))):
            bad = dict(receipt, clock=dict(clock, **{field: value}))
            with self.assertRaises(ValueError):
                first_attempt(bad, model, 1, 100)

    def test_export_binds_only_qualified_nominal_limits(self):
        source = self.plan["models"]["candidate"]["policy"]
        old = dict(model_id="base", reference_id="base",
                   coefficients={name: source[name] for name in ("instruction_ns_numerator", "rep_byte_ns_numerator", "ns_denominator")})
        operator = {"AONOHAKO_DURANTE_TIME_MODELS": json.dumps(dict(models=[old], profiles=[{}]))}
        result = qualify(self.plan, self.pairs)
        result["nominees"]["20011"]["qualified"] = False
        public = export_environment(self.plan, result, operator, True)
        worker = export_environment(self.plan, result, operator, False)
        for env, schema in ((public, 2), (worker, 1)):
            registry = json.loads(env[REGISTRY])
            self.assertEqual(registry["schema"], schema)
            self.assertEqual(len(registry["cases"]), 1)
            self.assertEqual(registry["cases"][0]["time_ms"], 116)
            self.assertEqual("wall_time_ms" in registry["cases"][0], schema == 2)
            self.assertEqual(env[AUTO], "on" if schema == 2 else "off")
            self.assertEqual(env[CONFIRM], env[AUTO])
        result["nominees"]["26003"]["qualified"] = False
        disabled = export_environment(self.plan, result, operator, True)
        self.assertEqual(json.loads(disabled[REGISTRY]), dict(schema=2, cases=[]))
        self.assertEqual((disabled[AUTO], disabled[CONFIRM]), ("off", "off"))
        with self.assertRaises(ValueError):
            export_environment(self.plan, result, operator, False)


if __name__ == "__main__":
    unittest.main()
