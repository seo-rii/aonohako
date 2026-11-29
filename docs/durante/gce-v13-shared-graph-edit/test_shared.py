import hashlib
import json
import unittest

from prepare_shared import HERE, load
from replay_shared import AC, PHASES, REGISTRY, TLE, WA, evaluate, verify_scope


class JointGate(unittest.TestCase):
    def setUp(self):
        self.plan = load(HERE / "plan.json")
        self.pairs = {}
        for phase in PHASES:
            for rep in range(self.plan["protocol"]["repetitions"]):
                for key, solver, ms, mode in self.plan["protocol"]["cells"]:
                    verdict = WA if mode == "wrong" else AC
                    native = dict(verdict=verdict, route="native", first_cpu_ns=None, final_cpu_ns=10, elapsed_ns=100)
                    candidate = dict(native, route="native" if mode == "swapped-id" else "direct")
                    self.pairs[phase, rep, key, solver, ms, mode] = dict(native=native, candidate=candidate)

    def test_one_wrong_direct_holds_back_entire_export(self):
        self.assertTrue(evaluate(self.plan, self.pairs)["passes"])
        self.pairs["repeat", 0, "2879", "one-row", 21, "correct"]["native"]["verdict"] = TLE
        result = evaluate(self.plan, self.pairs)
        self.assertFalse(result["passes"])
        self.assertEqual(sum(not x["passes"] for x in result["cases"]), 1)

    def test_unrelated_problem_at_same_input_cannot_run_clock(self):
        self.pairs["primary", 0, "20011", "radix", 22, "swapped-id"]["candidate"]["route"] = "direct"
        self.assertFalse(evaluate(self.plan, self.pairs)["passes"])

    def test_native_disagreement_on_fully_deferred_mixed_cell(self):
        for phase in PHASES:
            for rep in range(3):
                pair = self.pairs[phase, rep, "2879", "one-row", 21, "correct"]
                pair["candidate"].update(route="confirmed", first_cpu_ns=7)
                if phase == "repeat" and rep == 0:
                    pair["native"]["verdict"] = TLE
        result = evaluate(self.plan, self.pairs)
        self.assertTrue(result["passes"])
        self.assertEqual(result["boots"]["primary"]["first_cpu_ns"], 21)

    def test_rejects_duplicate_or_swapped_registry_entries(self):
        entries = []
        for k, d in self.plan["inputs"].items():
            for ms in d["limits_ms"]:
                entries.append(dict(problem_id=self.plan["problem_ids"][k], source_language="CPP20",
                                    stdin_sha256=hashlib.sha256(d["stdin"].encode()).hexdigest(), time_ms=ms,
                                    model_binding=self.plan["models"]["candidate"]["binding"]))
        env = {"AONOHAKO_DURANTE_JUDGE_AUTO": "off", "AONOHAKO_DURANTE_JUDGE_AUTO_CONFIRM_TIMEOUT": "off",
               REGISTRY: json.dumps(dict(schema=1, cases=entries))}
        verify_scope(self.plan, env, False)
        entries[-1] = entries[0]
        env[REGISTRY] = json.dumps(dict(schema=1, cases=entries))
        with self.assertRaises(ValueError):
            verify_scope(self.plan, env, False)
