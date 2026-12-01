from itertools import combinations
import json
from pathlib import Path
import unittest

from evaluate import verify_registration
from holdout import fixture, inputs

HERE = Path(__file__).resolve().parent


def brute_force(problem, input_bytes):
    _, *vals = input_bytes.split()
    n, *data = map(int, vals)
    if problem == "lis":
        return max(len(seq) for length in range(n+1) for seq in combinations(data, length)
                   if all(x < y for x, y in zip(seq, seq[1:])))
    if problem == "components":
        edges = iter(data[1:])
        reachable = [{i} for i in range(n)]
        for u, v in zip(edges, edges):
            reachable[u].add(v)
            reachable[v].add(u)
        for k in range(n):
            for s in reachable:
                if k in s:
                    s.update(reachable[k])
        return sum(len(s)-1 for s in reachable)//2
    edges = iter(data[1:])
    dist = [[10**10]*n for _ in range(n)]
    for i in range(n):
        dist[i][i] = 0
    for u, v, w in zip(edges, edges, edges):
        dist[u][v] = min(dist[u][v], w)
    for k in range(n):
        for i in range(n):
            for j in range(n):
                dist[i][j] = min(dist[i][j], dist[i][k]+dist[k][j])
    return sum((v+1)*d for v,d in enumerate(dist[0]) if d < 10**10)


class Holdouts(unittest.TestCase):
    def test_independent_tiny_oracles(self):
        for problem in ("lis","components","dag"):
            for seed in range(20):
                with self.subTest(problem=problem, seed=seed):
                    data, expected = fixture(problem, 9, seed)
                    self.assertEqual(brute_force(problem, data), int(expected))

    def test_registered_new_inputs(self):
        from hashlib import sha256
        reg = json.loads((HERE/"registration.json").read_bytes())
        verify_registration(reg)
        cases = {r["case"]:r for r in reg["cases"]}
        for problem, scale, data, expected in inputs():
            for lang in ("jvm","js","beam","pypy"):
                r = cases[f"{lang}-{problem}-{scale}"]
                self.assertEqual((r["input_sha256"],r["expected_stdout"]),
                                 (sha256(data).hexdigest(), expected))
