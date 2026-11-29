from pathlib import Path
import json
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from prepare_64 import HERE, REGISTRY, derive, load, roles
from replay_64 import verify_endpoint
from transfer_panel import endpoint_arm


class TestTwoServicePairs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        frozen = load(HERE / "registration.json")
        names = load(HERE / "protocol.json")["new_solvers"]
        cls.plan, _ = derive({n: frozen["payload"]["bin/" + n] for n in names})

    def test_installed_role_scopes_and_prices(self):
        files = roles(self.plan)
        for role in ("controller", "worker"):
            installed, research = [json.loads(json.loads(files[prefix + role + "-env.json"])[REGISTRY])["cases"]
                                   for prefix in ("", "diagnostic-")]
            scope = lambda row: (row["problem_id"], row["stdin_sha256"], row["time_ms"])
            self.assertEqual((len(installed), len(research)), (14, 4))
            self.assertTrue(set(map(scope, installed)).isdisjoint(map(scope, research)))
            for sample in research:
                nominal = next(r for r in installed if scope(r)[:2] == scope(sample)[:2])
                self.assertEqual((nominal["time_ms"], sample["time_ms"]), (64, 4000))
                self.assertEqual({k: v for k, v in nominal.items() if k not in ("time_ms", "confirm_completed_cpu")},
                                 {k: v for k, v in sample.items() if k != "time_ms"})
                self.assertNotIn("confirm_completed_cpu", sample)

    def test_identical_ample_bodies_use_isolated_services(self):
        hashes = load(HERE / "registration.json")["request_sha256"]
        def lookup(cell):
            return hashes[json.dumps(cell, separators=(",", ":"))]
        for key in self.plan["dc_keys"]:
            probe = [key, "rollback", 4000, "full-clock"]
            control = [key, "rollback", 4000, "off-limit"]
            self.assertEqual(lookup(probe), lookup(control))
            self.assertEqual(endpoint_arm("candidate", probe), "diagnostic")
            self.assertEqual(endpoint_arm("native", probe), "native")
            self.assertEqual(endpoint_arm("candidate", control), "candidate")
            with self.assertRaises(ValueError):
                verify_endpoint(dict(arm="candidate", cell=control, endpoint="diagnostic"))


if __name__ == "__main__":
    unittest.main()
