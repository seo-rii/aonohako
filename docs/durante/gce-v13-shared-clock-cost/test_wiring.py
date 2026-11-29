import json
import tarfile
import unittest

from prepare_cost import HERE, SHARED, derive, load
from replay_pilot import receipt_route


class ClockComparison(unittest.TestCase):
    def test_baseline_and_candidate_have_distinct_verified_bindings(self):
        plan, reg, _ = derive()
        self.assertNotEqual(plan["models"]["baseline"]["binding"], plan["models"]["candidate"]["binding"])
        self.assertEqual(plan["models"]["candidate"]["price"], "444139/750000")
        self.assertEqual(reg["request_sha256"], load(HERE / "registration.json")["request_sha256"])
        with tarfile.open(SHARED / "evidence/primary.tar.gz") as f:
            rows = map(json.loads, f.extractfile("output/trials.jsonl"))
            windows = map(json.loads, f.extractfile("output/exec-trace.txt"))
            for row, (index, events) in zip(rows, windows, strict=True):
                self.assertEqual(row["index"], index)
                if row["arm"] == "candidate" and row["result"].get("work_measurement_confirmation"):
                    break
            else:
                self.fail("no baseline confirmation for the binding regression")
        checked = (row["result"], row["stdout"], events)
        self.assertEqual(receipt_route(plan, row["cell"], "baseline", *checked)["route"], "confirmed")
        with self.assertRaisesRegex(ValueError, "confirmation does not match"):
            receipt_route(plan, row["cell"], "candidate", *checked)

    def test_previous_direct_fraction_is_checked_separately_for_each_family(self):
        plan, _, _ = derive()
        for boot in plan["historical_retention"].values():
            self.assertEqual(sorted(boot["baseline"].values()), [27, 30])
            self.assertEqual(sorted(boot["retained"].values()), [24, 30])
            self.assertEqual(boot["lost"], [{"cell": ["2879", "bit-vector", 21, "correct"], "trials": 3}])


if __name__ == "__main__":
    unittest.main()
