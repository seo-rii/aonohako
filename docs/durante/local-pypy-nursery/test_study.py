"""Guard the paired experiment's trial coverage, actual settings, outputs and accounting."""
import copy
import json
from pathlib import Path
import unittest

from study import summarize


class NurseryReplayTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.real = json.loads((Path(__file__).with_name("evidence.json")).read_bytes())

    def test_all_saved_medians(self):
        self.assertEqual(summarize(self.real), self.real["medians"])

    def test_measured_child_must_use_reported_nursery(self):
        changed = copy.deepcopy(self.real)
        changed["rows"][0]["nursery_events"][-1] *= 2
        with self.assertRaisesRegex(ValueError, "measured nursery"):
            summarize(changed)

    def test_reject_missing_repetition(self):
        changed = copy.deepcopy(self.real)
        changed["rows"].pop()
        with self.assertRaises(ValueError):
            summarize(changed)

    def test_refuse_different_implementation_library(self):
        changed = copy.deepcopy(self.real)
        changed["probes"]["4M"]["library_sha256"]["libpypy3.11-c.so"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "runtime libraries"):
            summarize(changed)

    def test_check_expected_output_and_cpu_accounting(self):
        for field, value in [("stdout_sha256", "0" * 64), ("cpu_ns", 0)]:
            with self.subTest(field=field):
                changed = copy.deepcopy(self.real)
                changed["rows"][0][field] = value
                with self.assertRaises(ValueError):
                    summarize(changed)


if __name__ == "__main__":
    unittest.main()
