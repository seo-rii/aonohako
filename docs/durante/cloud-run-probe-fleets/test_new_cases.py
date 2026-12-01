from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from new_cases import MANAGED_SIZES, NATIVE_SIZES, PREVIOUS, SCALES, managed_inputs, native_inputs, pattern_case, tree_case
from native import pattern_matches

HERE = Path(__file__).resolve().parent


class FreshInputsTest(unittest.TestCase):
    def test_new_managed_inputs_are_disjoint_from_all_previous_fixtures(self):
        previous = json.loads((PREVIOUS / "registration.json").read_bytes())
        known = {row["input_sha256"] for row in previous["cases"]}
        cases = list(managed_inputs())
        self.assertEqual({(p, s) for p, s, _, _ in cases}, {(p, s) for p in MANAGED_SIZES for s in SCALES})
        self.assertEqual(len({d for _, _, d, _ in cases}), 9)
        for problem, scale, data, answer in cases:
            with self.subTest(problem=problem, scale=scale):
                self.assertNotIn(sha256(data).hexdigest(), known)
                self.assertEqual(data.splitlines()[0].decode(), problem)
                self.assertEqual(answer, f"{int(answer)}\n")

    def test_pattern_matches_include_overlaps(self):
        for pattern, text in ((b"a", b"aaaa"), (b"aba", b"abababa"), (b"abcd", b"aaaa")):
            expected = sum(text.startswith(pattern, i) for i in range(len(text)))
            self.assertEqual(pattern_matches(pattern, text), expected)
        for seed in range(8):
            data, answer = pattern_case(181, 7, seed)
            _, p, text = data.splitlines()
            self.assertEqual(int(answer), sum(text.startswith(p, i) for i in range(len(text))))

    def test_tree_expected_answers_against_all_spanning_trees(self):
        for seed in range(6):
            data, expected = tree_case(4, seed)
            _, _, *lines = data.splitlines()
            edges = [tuple(map(int, line.split())) for line in lines]
            best = None
            for selected in combinations(edges, 3):
                reached = {0}
                for _ in range(3):
                    for u, v, _ in selected:
                        if u in reached or v in reached:
                            reached.update((u, v))
                if len(reached) == 4:
                    weight = sum(w for _, _, w in selected)
                    best = weight if best is None else min(best, weight)
            self.assertEqual(int(expected), best)

    def test_both_native_runtime_programs_return_every_registered_answer(self):
        with tempfile.TemporaryDirectory() as scratch:
            target = Path(scratch) / "contest"
            subprocess.run(["c++", "-O2", "-std=c++17", HERE / "native.cpp", "-o", target], check=True)
            cases = list(native_inputs())
            self.assertEqual({(p,s) for p,s,_,_ in cases}, {(p,s) for p in NATIVE_SIZES for s in SCALES})
            for problem, scale, data, expected in cases:
                for command in ([target], [sys.executable, "-B", HERE / "native.py"]):
                    with self.subTest(command=str(command[0]), problem=problem, scale=scale):
                        result = subprocess.run(command, input=data, capture_output=True, check=True, timeout=30)
                        self.assertEqual(result.stdout, expected.encode())
                        self.assertEqual(result.stderr, b"")


if __name__ == "__main__":
    unittest.main()
