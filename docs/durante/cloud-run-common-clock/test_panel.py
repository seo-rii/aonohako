"""Check independent gold and the complete sealed panel over ordinary program entry points."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import unittest

from make_panel import MASK, checksum, coin_answer

PANEL = os.environ.get("COMMON_CLOCK_PANEL")


class OracleTest(unittest.TestCase):
    def test_partition_and_small_coin_oracles(self):
        for seed in (0, 1, MASK):
            state = seed
            for i in range(17):
                self.assertEqual(checksum(i, seed), state)
                state = (state * 6364136223846793005 + 1442695040888963407) & MASK
        self.assertEqual(coin_answer(6, (1, 3, 4)), 2)
        self.assertEqual(coin_answer(13, (6, 10)), -1)


@unittest.skipUnless(PANEL, "set COMMON_CLOCK_PANEL to the built payload directory")
class SealedProgramsTest(unittest.TestCase):
    def test_actual_executables_and_known_sort_case(self):
        folder = Path(PANEL)
        panel = json.loads((folder / "panel.json").read_bytes())
        self.assertEqual(len({c["case"] for c in panel["cases"]}), 20)
        for path, digest in panel["files"].items():
            self.assertEqual(hashlib.sha256((folder / path).read_bytes()).hexdigest(), digest)
        for row in panel["cases"]:
            with self.subTest(case=row["case"]):
                if row["case"] == "historic-pypy3":
                    self.assertEqual((row["program_sha256"], row["input_sha256"], row["stdout_sha256"]),
                                     ("1f51a18f888757ade1b0007d9dfbfe23a2f2bdc281c0fa04a2580e9e7f3cbfce",
                                      "0f3633c0ecb81f7639c3fe70873b438e74fb8960c68f7c39e6a8eac795e70a32",
                                      "b2dc619c6e3fdb51113cecb0f4bd96c421bcd547a6903f42045b158b9c4261f7"))
                program = row["command"]
                if row["language"] == "PYPY3" and not Path(program[0]).exists():
                    self.skipTest("PyPy is exercised in the registered Cloud Run image")
                res = subprocess.run(program, input=row["stdin"].encode(), cwd=folder, capture_output=True,
                                     timeout=30, check=True)
                self.assertEqual(res.stderr, b"")
                self.assertEqual(res.stdout, row["expected_stdout"].encode())
