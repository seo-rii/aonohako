import random
import subprocess
import tempfile
import unittest
from pathlib import Path

from fixtures import cases

HERE = Path(__file__).resolve().parent


class SuccessorHoldout(unittest.TestCase):
    def test_answers_follow_input_edges(self):
        f = cases()["holdout"]
        header, targets, *queries = f["stdin"].splitlines()
        n, q = map(int, header.split())
        edges = list(map(int, targets.split()))
        answers = list(map(int, f["expected_stdout"].splitlines()))
        self.assertEqual((len(edges), len(queries), len(answers)), (n, q, q))
        for i in [0, 1, 2, 3, 4, *range(9, q, 59), q - 1]:
            node, steps = map(int, queries[i].split())
            for _ in range(steps):
                node = edges[node - 1]
            self.assertEqual(node, answers[i])

    def test_rolling_queries_on_small_graphs(self):
        rng = random.Random(5235)
        with tempfile.TemporaryDirectory() as tmp:
            executable = Path(tmp) / "rolling"
            subprocess.run(["g++", "-std=c++20", "-O2", str(HERE / "rolling.cpp"), "-o", str(executable)], check=True)
            for size in (1, 2, 11, 64, 127):
                edges = [rng.randrange(size) for _ in range(size)]
                qs = [(u, k) for u in range(size) for k in (0, 1, 128, 255, (1 << 64) - 1)]
                answers = []
                for u, k in qs:
                    seen, path = {}, []
                    while u not in seen:
                        seen[u] = len(path)
                        path.append(u)
                        u = edges[u]
                    i = seen[u]
                    answers.append(path[k if k < len(path) else i + (k - i) % (len(path) - i)] + 1)
                stdin = f"{size} {len(qs)}\n" + " ".join(str(v + 1) for v in edges) + "\n"
                stdin += "".join(f"{u + 1} {k}\n" for u, k in qs)
                out = subprocess.run([executable], input=stdin, text=True, capture_output=True, check=True, timeout=5)
                self.assertEqual(list(map(int, out.stdout.split())), answers)
