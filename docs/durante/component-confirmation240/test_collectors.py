from collections import Counter
import importlib.util
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from collectors import stage
from prepare import CASE_COUNT, GCE_REPEATS, reference_schedule


class CollectorScheduleTest(unittest.TestCase):
    def test_each_registered_case_appears_once_per_round_in_the_guest_schedule(self):
        names = [f"case-{i}" for i in range(CASE_COUNT)]
        expected = list(reference_schedule(names))
        self.assertEqual(len(expected), CASE_COUNT * GCE_REPEATS)
        self.assertEqual(len(set(expected)), len(expected))
        self.assertEqual(list(reference_schedule(list(reversed(names)))), expected)
        with self.assertRaises(ValueError):
            list(reference_schedule(names[:-1] + [names[0]]))
        with TemporaryDirectory() as tmp:
            dest = Path(tmp) / "collectors"
            stage(dest)
            spec = importlib.util.spec_from_file_location("expanded_guest_contract", dest / "gce/contract.py")
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            self.assertEqual(list(module.schedule(names, GCE_REPEATS)), expected)
            self.assertEqual(Counter(rep for rep, _ in expected), dict.fromkeys(range(1, GCE_REPEATS + 1), CASE_COUNT))


if __name__ == "__main__":
    unittest.main()
