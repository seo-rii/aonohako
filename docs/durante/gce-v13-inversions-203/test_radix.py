"""Run both public submissions against a quadratic oracle through stdin and stdout."""
from pathlib import Path
import subprocess
import tempfile
import unittest


def generated_pairs(batches, width, alphabet, state):
    strict = equal = 0
    for _ in range(batches):
        values = []
        for _ in range(width):
            state ^= (state << 13) & 0xffffffff
            state ^= state >> 17
            state ^= (state << 5) & 0xffffffff
            value = state % alphabet
            strict += sum(previous > value for previous in values)
            equal += values.count(value)
            values.append(value)
    return strict, strict + equal


class RadixSubmissionTest(unittest.TestCase):
    def test_strict_and_inclusive_answers(self):
        source = Path(__file__).resolve().with_name("radix.cpp")
        cases = [(0, 8, 4, 17), (1, 0, 1, 0), (3, 1, 1, 0), (2, 8, 1, 0)]
        cases.extend((2, 31, alphabet, seed)
                     for alphabet in (2, 3, 4, 5, 7, 8, 9, 4096)
                     for seed in (0, 1, 658417, 0xffffffff))
        with tempfile.TemporaryDirectory() as folder:
            for variant, flags in enumerate(([], ["-DCOUNT_TIES"])):
                exe = Path(folder) / "submission"
                subprocess.run(["g++-12", "-std=c++20", "-O2", *flags, source, "-o", exe], check=True)
                for case in cases:
                    with self.subTest(variant=variant, case=case):
                        data = " ".join(map(str, case)) + "\n"
                        answer = generated_pairs(*case)[variant]
                        result = subprocess.run([exe], input=data, text=True, capture_output=True,
                                                check=True, timeout=5)
                        self.assertEqual(result.stdout, f"{answer}\n")


if __name__ == "__main__":
    unittest.main()
