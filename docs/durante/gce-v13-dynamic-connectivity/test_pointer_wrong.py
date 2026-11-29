"""The wrong submission finishes the same walks and prints each zero-based vertex."""
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest

HERE = Path(__file__).resolve().parent


class WrongPointer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        build = tempfile.TemporaryDirectory()
        cls.addClassCleanup(build.cleanup)
        cls.exe = Path(build.name) / "pointer_off_by_one"
        subprocess.run(["g++", "-std=c++20", "-O2", HERE / "solvers/pointer_off_by_one.cpp",
                        "-o", cls.exe], check=True)

    def test_complete_wrong_output_on_every_registered_graph(self):
        for directory in ("gce-v13-functional-successor", "gce-v13-completed-successor"):
            cases = runpy.run_path(str(HERE.parent / directory / "fixtures.py"))["cases"]()
            for key, fixture in cases.items():
                with self.subTest(case=key):
                    result = subprocess.run([self.exe], input=fixture["stdin"], text=True,
                                            capture_output=True, timeout=15, check=True)
                    expected = fixture["expected_stdout"]
                    self.assertNotEqual(result.stdout, expected)
                    self.assertEqual(result.stdout, "".join(f"{int(line) - 1}\n"
                                                            for line in expected.splitlines()))

    def test_self_loop_zero_steps_and_uint64_max(self):
        result = subprocess.run([self.exe], input="1 2\n1\n1 0\n1 18446744073709551615\n",
                                text=True, capture_output=True, timeout=5, check=True)
        self.assertEqual(result.stdout, "0\n0\n")


if __name__ == "__main__":
    unittest.main()
