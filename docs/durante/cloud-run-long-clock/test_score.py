"""Check that a target journal still represents the registered worker and its measurements."""
import gzip
import json
import shutil
from pathlib import Path
import tempfile
import unittest

from replay import HERE, evaluate, observations, read


class ReceiptTest(unittest.TestCase):
    def modified(self, patch):
        reg = read(HERE / "registration.json")
        cases = {c["case"]: c for c in reg["control_cases"] + reg["targets"]}
        source = HERE / "evidence/h0"
        raw = gzip.decompress((source / "trials.jsonl.gz").read_bytes())
        lines = [json.loads(line) for line in raw.splitlines()]
        patch(lines)
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / "identity.json").write_bytes((source / "identity.json").read_bytes())
            (folder / "trials.jsonl.gz").write_bytes(gzip.compress(
                b"\n".join(json.dumps(row).encode() for row in lines)))
            observations(folder, "h0", reg, cases)

    def test_replaced_worker_during_target(self):
        with self.assertRaisesRegex(ValueError, "identity changed"):
            self.modified(lambda rows: rows[-1].update(instance_uuid="another-worker"))

    def test_missing_target(self):
        with self.assertRaises(ValueError):
            self.modified(lambda rows: rows.pop())


    def test_gce_component_tampering_preserving_total(self):
        with tempfile.TemporaryDirectory() as temp:
            evidence = Path(temp) / "evidence"
            shutil.copytree(HERE / "evidence", evidence)
            journal = evidence / "gce/trials.jsonl.gz"
            lines = gzip.decompress(journal.read_bytes()).splitlines(keepends=True)
            row = json.loads(lines[0])
            row["user_ns"] -= 1000
            row["system_ns"] += 1000
            self.assertGreaterEqual(row["user_ns"], 0)
            self.assertEqual(row["user_ns"] + row["system_ns"], row["cpu_ns"])
            lines[0] = json.dumps(row, sort_keys=True, separators=(",", ":")).encode() + b"\n"
            journal.write_bytes(gzip.compress(b"".join(lines)))
            with self.assertRaisesRegex(ValueError, "GCE reference audit"):
                evaluate(evidence)


if __name__ == "__main__":
    unittest.main()
