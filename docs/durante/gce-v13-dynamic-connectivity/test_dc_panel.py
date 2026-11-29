import json
import unittest

from prepare_dc import HERE, PRIOR, REGISTRY, derive, environment, load
from dc_panel import ordinary
from score_dc import PHASES, TLE, WA, pointer_boundary, wrong_output


class DynamicPanelTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        reg = load(HERE / "registration.json")
        cls.names = [*load(HERE / "protocol.json")["solvers"], "pointer_off_by_one"]
        cls.plan, cls.prior = derive({n: reg["payload"]["bin/" + n] for n in cls.names})

    def test_new_controls_and_submitted_wrong_program(self):
        plan = self.plan
        cells = plan["protocol"]["cells"]
        self.assertEqual(len(set(map(tuple, cells))), 83)
        for key in plan["dc_keys"]:
            for solver in plan["dc_solvers"]:
                self.assertIn([key, solver, 1000, "off-limit"], cells)
                for ms in (32, 64):
                    self.assertIn([key, solver, ms, "correct"], cells)
        artifact = dict(name="Main", mode="exec", data_b64="AA==")
        for key in plan["successor_keys"]:
            for ms in (96, 1000):
                body = ordinary(plan, [key, "pointer_off_by_one", ms, "wrong-submission"], artifact)
                self.assertEqual(body["expected_stdout"], plan["inputs"][key]["expected_stdout"])
                self.assertEqual(body["problem_id"], plan["problem_ids"][key])
        self.assertEqual(wrong_output("17\n1\n"), "16\n0\n")

    def test_role_scope_and_previous_entries(self):
        for public in (True, False):
            registry = json.loads(json.loads(environment(self.plan, public))[REGISTRY])
            self.assertEqual(registry["schema"], 2 if public else 1)
            self.assertEqual(len(registry["cases"]), 16)
            rows = [row for row in registry["cases"] if row["problem_id"] == "dynamic-connectivity-pilot"]
            self.assertEqual(len(rows), 6)
            self.assertEqual({(row["time_ms"], row["stdin_sha256"]) for row in rows},
                             {(ms, entry["stdin_sha256"]) for entry in load(HERE / "cases.json").values()
                              if entry["problem_id"] == "dynamic-connectivity-pilot" for ms in (32, 64)})
            self.assertTrue(all(row.get("confirm_completed_cpu", False) == public for row in rows))

    def boundary_rows(self):
        rows = {}
        for key, verdict in (("linear", WA), ("permuted", TLE), ("holdout", TLE)):
            for phase in PHASES:
                for rep in range(3):
                    rows[phase, rep, key, "pointer_off_by_one", 96, "wrong-submission"] = dict(
                        native=dict(verdict=verdict), candidate=dict(verdict=verdict, route="confirmed",
                                confirmation="completed_cpu", first_cpu_ns=99_000_000))
        return rows

    def test_genuine_wrong_answer_requires_both_final_outcomes(self):
        rows = self.boundary_rows()
        self.assertTrue(pointer_boundary(rows)["passes"])
        for key, arms in rows.items():
            if key[2] == "linear":
                arms["candidate"]["confirmation"] = "virtual_clock"
        self.assertFalse(pointer_boundary(rows)["passes"])

    def test_mixed_native_wrong_program_cannot_be_issued_directly(self):
        rows = self.boundary_rows()
        k = next(k for k in rows if k[2] == "holdout")
        rows[k]["native"]["verdict"] = WA
        self.assertTrue(pointer_boundary(rows)["passes"])
        rows[k]["candidate"].update(route="direct", verdict=WA, confirmation=None)
        self.assertFalse(pointer_boundary(rows)["passes"])


if __name__ == "__main__":
    unittest.main()
