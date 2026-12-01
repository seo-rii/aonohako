import gzip
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from replay import HERE, observations, read, score


class PairedReceiptTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reg = read(HERE / "registration.json")
        cls.cases = {c["case"]: c for c in cls.reg["control_cases"] + cls.reg["targets"]}

    def validate_modified(self, patch):
        source = HERE / "evidence/h0"
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            shutil.copyfile(source / "identity.json", folder / "identity.json")
            rows = [json.loads(line) for line in gzip.decompress((source / "trials.jsonl.gz").read_bytes()).splitlines()]
            patch(rows)
            (folder / "trials.jsonl.gz").write_bytes(gzip.compress(b"\n".join(json.dumps(r).encode() for r in rows)))
            observations(folder, "h0", self.reg, self.cases)

    def test_missing_second_policy(self):
        with self.assertRaises(ValueError):
            self.validate_modified(lambda rows: rows.pop())

    def test_silent_policy_failure(self):
        def patch(rows):
            row = next(r for r in rows if r["policy"] == "off")
            row["effective_thp_disable"] = 0
        with self.assertRaisesRegex(ValueError, "wrong policy"):
            self.validate_modified(patch)

    def test_worker_replacement(self):
        with self.assertRaisesRegex(ValueError, "mismatched receipt or identity"):
            self.validate_modified(lambda rows: rows[-1].update(instance_uuid="replacement"))

    def test_both_references_reported_for_same_estimate(self):
        registry = dict(controls=[str(i) for i in range(24)], targets=[dict(case="held")])
        def panel(repeats):
            return {(mode, case): [dict(cpu_ns=value)] * repeats for mode in ("default", "off")
                    for case, value in [(k, 100) for k in registry["controls"]] + [("held", 200 if mode == "off" else 100) ]}
        result = score(registry, panel(7), [panel(3) for _ in range(5)], [[100]*7 for _ in range(24)])
        own, ordinary = (result[key]["rows"]["held"] for key in ("off", "off_vs_ordinary"))
        self.assertEqual(own["estimate_ns"], ordinary["estimate_ns"])
        self.assertTrue(own["within_30"])
        self.assertFalse(ordinary["within_30"])


if __name__ == "__main__":
    unittest.main()
