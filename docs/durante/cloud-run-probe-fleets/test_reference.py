"""Exercise fixed reference export, the calibration CLI and rejected inputs."""
import gzip
from hashlib import sha256
from itertools import islice
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from export_reference import ORIGINAL, export_reference, ordered_workers

HERE = Path(__file__).resolve().parent


class ReferenceTests(unittest.TestCase):
    def test_export_to_calibrate_cli(self):
        registration = json.loads((ORIGINAL / "registration.json").read_bytes())
        keys = registration["control_keys"]
        workers = []
        for slot in range(12):
            # Reverse dictionary insertion order to catch accidental positional matching.
            probes = {key: [] for key in reversed(keys)}
            with gzip.open(ORIGINAL / f"evidence/h{slot}/trials.jsonl.gz", "rt") as journal:
                for line in islice(journal, 3 * len(keys)):
                    row = json.loads(line)
                    probes[row["case"]].append(row["cpu_ns"])
            workers.append(probes)

        with tempfile.TemporaryDirectory() as tmp:
            worker_path = Path(tmp) / "workers.json"
            worker_path.write_text(json.dumps(workers))
            probes_path = Path(tmp) / "boot.json"
            export = subprocess.check_output([sys.executable, "-B", HERE / "export_reference.py",
                                              "--workers", worker_path])
            probes_path.write_bytes(export)
            result = subprocess.check_output([sys.executable, "-B", ORIGINAL / "clock_model.py",
                                              "calibrate", probes_path])
        exported = json.loads(export)
        self.assertEqual(exported["control_keys"], keys)
        self.assertEqual([len(group) for group in exported["reference"]], [7] * 24)
        expected = json.loads((ORIGINAL / "results.json").read_bytes())["workers"]
        self.assertEqual(json.loads(result), {"schema": 1, "workers": expected})

    def test_first_five_export_and_other_fleet_sizes(self):
        reference = export_reference(ORIGINAL)
        keys = reference["control_keys"]
        slots = []
        for slot in range(5):
            # The times identify the slot, the registered probe and the repetition.
            slots.append({keys[p]: [1000 * (slot + 1) + 3 * p + rep for rep in range(3)]
                          for p in reversed(range(len(keys)))})
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "workers.json"
            path.write_text(json.dumps(slots))
            raw = subprocess.check_output([sys.executable, "-B", HERE / "export_reference.py", "--workers", path])
            expected = [[slot[key] for key in keys] for slot in slots]
            self.assertEqual(json.loads(raw), {**reference, "workers": expected})
            for n in (0, 4, 6, 11, 13):
                path.write_text(json.dumps([slots[0]] * n))
                with self.subTest(slots=n), self.assertRaisesRegex(ValueError, "first 5 or all 12"):
                    ordered_workers(path, keys)

    def test_changed_reference_and_forged_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shutil.copy(ORIGINAL / "registration.json", root)
            gce = root / "evidence" / "gce"
            shutil.copytree(ORIGINAL / "evidence" / "gce", gce)
            journal = gce / "trials.jsonl.gz"
            journal.write_bytes(gzip.compress(gzip.decompress(journal.read_bytes()) + b"\n"))
            with self.assertRaisesRegex(ValueError, "execution journal digest"):
                export_reference(root)
            receipt = gce / "cloud.json"
            data = json.loads(receipt.read_bytes())
            data["journal_sha256"] = sha256(gzip.decompress(journal.read_bytes())).hexdigest()
            receipt.write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError, "Milan receipt digest"):
                export_reference(root)

    def test_worker_requires_known_controls_and_three_cpu_measurements(self):
        keys = export_reference(ORIGINAL)["control_keys"]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "workers.json"
            for bad in (dict(unknown=[1, 2, 3]), {keys[0]: [1, True, 3]}, {keys[0]: [1, 2]}):
                slots = [{key: [1, 2, 3] for key in keys} for _ in range(12)]
                slots[-1].update(bad)
                path.write_text(json.dumps(slots))
                with self.subTest(bad=bad), self.assertRaises(ValueError):
                    ordered_workers(path, keys)


if __name__ == "__main__":
    unittest.main()
