import gzip
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import score


class MilanStudyTests(unittest.TestCase):
    def test_an_exact_answer_is_required_even_with_a_valid_native_hash(self):
        reg = score.read(score.HERE / "registration.json")
        outputs = score.checked_cases(reg)
        source = score.EVIDENCE / "cloud"
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td)
            shutil.copyfile(source/"identity.json", folder/"identity.json")
            with gzip.open(source/"trials.jsonl.gz", "rt") as raw:
                rows = list(map(json.loads, raw))
            rows[0]["stdout"] += " "
            with gzip.open(folder/"trials.jsonl.gz", "wt") as out:
                for row in rows:
                    out.write(json.dumps(row)+"\n")
            with self.assertRaisesRegex(ValueError, "native output"):
                score.observe(folder, reg, outputs, 3)

    def test_admission_cannot_skip_an_earlier_matching_cpu(self):
        reg = score.read(score.HERE / "registration.json")
        source = score.EVIDENCE / "cloud"
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td)/"cloud"
            folder.mkdir()
            for name in ("cleanup.json", "enrollment.json", "independent-deletion.json"):
                shutil.copyfile(source/name, folder/name)
            decision = score.read(source/"outcome.json")
            decision["slot"] += 1
            (folder/"outcome.json").write_text(json.dumps(decision))
            with patch.object(score, "EVIDENCE", folder.parent), self.assertRaisesRegex(ValueError, "first matching"):
                score.verify_cloud(reg, score.read(source/"identity.json"))
