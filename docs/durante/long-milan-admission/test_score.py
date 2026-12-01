from fractions import Fraction
import gzip
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest

import score


class TrialTests(unittest.TestCase):
    def test_first_match_and_cap(self):
        rule = score.read(score.HERE / "registration.json")
        match = rule["cpu_model"]
        self.assertEqual(score.first_match(["other"]*3 + ["other", match, match], rule), 4)
        self.assertIsNone(score.first_match(["other"]*12, rule))
        for invalid in (["other"]*9, [match] + ["other"]*5, [match]):
            with self.assertRaises(ValueError):
                score.first_match(invalid, rule)

    def test_no_eligible_worker_withholds_accuracy(self):
        result = score.evaluate()
        self.assertFalse(result["available"])
        self.assertEqual((result["placements"], result["cloud_runs"], result["gce_runs"]), (12, 0, 56))
        self.assertNotIn("within_30", result)
        self.assertNotIn("cases", result)

    def test_inclusive_bound_uses_exact_rationals(self):
        scale = Fraction(183855269, 261566250)
        limit = [3,10]
        targets = {name:{"runtime":"synthetic"} for name in ("low","high","over")}
        cloud = {"low":[7 * scale.denominator]*3,"high":[13 * scale.denominator]*3,
                 "over":[13 * scale.denominator + 1]*3}
        truth = {k:[10 * scale.numerator]*7 for k in targets}
        report = score.compare({"scale":scale.as_integer_ratio(),"target_fraction":limit},targets,cloud,truth)
        self.assertEqual(report["within_30"], 2)
        self.assertEqual(report["misses"], ["over"])
        self.assertFalse(report["qualifies"])

    def test_changed_reference_output_is_rejected(self):
        source = score.SOURCE / "evidence/gce"
        reg = score.read(score.SOURCE / "registration.json")
        targets = {t["case"]:t for t in reg["targets"]}
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            shutil.copyfile(source / "identity.json", folder / "identity.json")
            rows = gzip.decompress((source / "trials.jsonl.gz").read_bytes()).splitlines()
            first = json.loads(rows[0])
            first["stdout_sha256"] = ""
            rows[0] = json.dumps(first).encode()
            (folder / "trials.jsonl.gz").write_bytes(gzip.compress(b"\n".join(rows)))
            with self.assertRaisesRegex(ValueError, "output"):
                score.observations(folder, reg, targets, reg["orders"]["gce"], 7, "AMD EPYC 7B13")


if __name__ == "__main__":
    unittest.main()
