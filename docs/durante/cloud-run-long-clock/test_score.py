"""Check two ways a target journal can stop representing the registered worker."""
import gzip
import json
from pathlib import Path
import tempfile
import unittest

from replay import HERE, observations, read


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


if __name__ == "__main__":
    unittest.main()
