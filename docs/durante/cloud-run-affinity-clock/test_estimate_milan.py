from collections import defaultdict
import gzip
import json
from pathlib import Path
import unittest
from estimate_milan import estimate, MODEL

HERE = Path(__file__).resolve().parent


class SharedClockTest(unittest.TestCase):
    def test_unseen_identifiers_and_no_per_language_coefficients(self):
        base = dict(instance_uuid="instance", service="s", revision="v", cpu_model=MODEL, returncode=0,
                    accounting="linux_wait4_child_user_plus_system_us")
        for key in ("executable", "program", "input", "stdout", "guest", "panel"):
            base[key + "_sha256"] = "9" * 64
        rows = [dict(base, ordinal=i+1, rep=i, cpu_ns=t, user_ns=t, system_ns=0)
                for i, t in enumerate([999999999, 400000, 1000000])]
        self.assertEqual(estimate(rows)["cpu_ns"], 702901)
        for row in rows:
            row.update(case="unseen-submission", problem="new contest final", language="new runtime")
        self.assertEqual(estimate(rows)["cpu_ns"], 702901)
        for field, value in (("ordinal", 2), ("rep", 1), ("cpu_model", "other"), ("cpu_ns", 0),
                             ("mode", "single"), ("input_sha256", "8"*64), ("returncode", 1)):
            with self.subTest(field=field), self.assertRaises(ValueError):
                estimate([dict(rows[0], **{field:value}), *rows[1:]])

    def test_every_eligible_real_receipt_group_reproduces_its_observation(self):
        recorded = json.loads((HERE / "results.json").read_bytes())
        checked = 0
        for host in recorded["matching"]:
            groups = defaultdict(list)
            path = HERE / "evidence" / host / "trials.jsonl.gz"
            for line in gzip.decompress(path.read_bytes()).splitlines():
                row = json.loads(line)
                if row["mode"] == "default":
                    groups[row["case"]].append(row)
            for r in recorded["observations"]:
                if r["host"] == host and r["mode"] == "default":
                    actual = estimate(groups[r["case"]])
                    self.assertEqual(actual["native_median_ns"], r["raw_cpu_ns"])
                    self.assertLessEqual(abs(actual["cpu_ns"] - r["estimated_ns"]), 0.5)
                    checked += 1
        self.assertEqual(checked, 60 * len(recorded["matching"]))
