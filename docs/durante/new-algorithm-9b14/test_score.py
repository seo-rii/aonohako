from fractions import Fraction
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import score
from score import first_eligible


class Enrollment(unittest.TestCase):
    rule = {"cpu_model": "AMD EPYC 9B14", "max_placements": 12, "batch_size": 3}

    def test_stop_at_earliest_match(self):
        self.assertEqual(first_eligible(["other"] * 3 + ["other", self.rule["cpu_model"], self.rule["cpu_model"]], self.rule), 4)
        with self.assertRaisesRegex(ValueError, "wrong batch"):
            first_eligible([self.rule["cpu_model"]] + ["other"] * 5, self.rule)

    def test_missing_slot_rejected(self):
        with self.assertRaisesRegex(ValueError, "incomplete placement"):
            first_eligible(["other", self.rule["cpu_model"]], self.rule)

    def test_no_match_requires_all_twelve(self):
        self.assertIsNone(first_eligible(["other"] * 12, self.rule))
        with self.assertRaisesRegex(ValueError, "wrong batch"):
            first_eligible(["other"] * 9, self.rule)


class Replay(unittest.TestCase):
    def test_wrong_selected_slot_is_rejected(self):
        with TemporaryDirectory() as temp:
            evidence = Path(temp) / "evidence"
            shutil.copytree(score.EVIDENCE, evidence)
            path = evidence / "outcome.json"
            outcome = json.loads(path.read_bytes())
            outcome["slot"] = -1
            path.write_text(json.dumps(outcome))
            with patch.object(score, "EVIDENCE", evidence), self.assertRaisesRegex(ValueError, "admission decision"):
                score.evaluate()

    def test_unrounded_error_determines_deadline(self):
        report = score.evaluate()
        case = report["cases"]["beam-euler-trail-medium"]
        error = Fraction(*case["estimate_ns"]) / case["gce_ns"] - 1
        self.assertTrue(Fraction(-301, 1000) < error < Fraction(-3, 10))
        self.assertFalse(case["within_30"])
        self.assertFalse(report["qualifies"])


if __name__ == "__main__":
    unittest.main()
