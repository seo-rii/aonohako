import contextlib
import io
import json
import tempfile
from pathlib import Path
from unittest.mock import patch
import unittest

from prepare_three import HERE, derive, environment, load, sha
from replay_shared import main, verify_scope
from three_panel import ordinary


class RegisteredWiring(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan, cls.parent, cls.coins = derive()
        cls.registered = load(HERE / "registration.json")

    def test_prior_public_requests_preserved(self):
        requests = self.registered["request_sha256"]
        self.assertEqual(self.registered["expected_rows"], {".": 360})
        for cell, digest in self.parent["request_sha256"].items():
            key, solver, ms, mode = json.loads(cell)
            if mode == "swapped-id":
                mode = "swap-graph" if key == "2879" else "swap-edit"
            self.assertEqual(requests[json.dumps([key, solver, ms, mode], separators=(",", ":"))], digest)
        for cell, digest in self.coins["request_sha256"].items():
            key, solver, ms, mode = json.loads(cell)
            if ms in self.plan["inputs"][key]["limits_ms"] and mode in ("correct", "wrong"):
                self.assertEqual(requests[cell], digest)

    def test_exact_seven_scopes_on_both_roles(self):
        for role in ("controller", "worker"):
            public = role == "controller"
            raw = environment(self.plan, self.parent, public)
            self.assertEqual(sha(raw), self.registered["payload"][role + "-env.json"])
            settings = json.loads(raw)
            verify_scope(self.plan, settings, public)
            registry = json.loads(settings["AONOHAKO_DURANTE_JUDGE_CASES"])
            self.assertEqual(len(registry["cases"]), 7)
            self.assertEqual(len({case["model_binding"] for case in registry["cases"]}), 1)

    def test_both_roles_withhold_bytes_when_the_joint_gate_fails(self):
        failed = {"passes": False}
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            (path / "results.json").write_text(json.dumps(failed))
            for role in ("controller", "worker"):
                with patch("sys.argv", ["replay_three.py", "--" + role + "-env"]), contextlib.redirect_stdout(io.StringIO()) as output:
                    with self.assertRaisesRegex(ValueError, "preregistered gate"):
                        main(path, lambda payload: (failed, {role: b"must not be emitted"}))
                self.assertEqual(output.getvalue(), "")

    def test_routing_controls_modify_only_identity_or_limit(self):
        artifact = dict(name="Main", mode="exec", data_b64="Zg==")
        for key, solver, ms, mode in self.plan["protocol"]["cells"]:
            if mode in ("correct", "wrong"):
                continue
            nominal = self.plan["inputs"][key]["limits_ms"]
            original = ordinary(self.plan, [key, solver, ms if mode != "off-limit" else nominal[0], "correct"], artifact)
            trial = ordinary(self.plan, [key, solver, ms, mode], artifact)
            if mode == "off-limit":
                self.assertNotIn(ms, nominal)
                self.assertEqual(original["problem_id"], trial["problem_id"])
                original["limits"]["time_ms"] = trial["limits"]["time_ms"]
            else:
                self.assertNotEqual(original["problem_id"], trial["problem_id"])
                original["problem_id"] = trial["problem_id"]
            self.assertEqual(original, trial)


if __name__ == "__main__":
    unittest.main()
