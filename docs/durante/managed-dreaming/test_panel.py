"""Check the independent oracle against exhaustive optimal road placement."""
from itertools import combinations
from random import Random
import unittest

from panel import SHAPES, forest, oracle


def exhaustive(n, edges, link):
    missing = n - len(edges) - 1
    existing = {(min(u, v), max(u, v)) for u, v, _ in edges}
    candidates = [pair for pair in combinations(range(n), 2) if pair not in existing]
    best = float("inf")
    for added in combinations(candidates, missing):
        matrix = [[float("inf")] * n for _ in range(n)]
        for u in range(n):
            matrix[u][u] = 0
        for u, v, w in [*edges, *((a, b, link) for a, b in added)]:
            matrix[u][v] = matrix[v][u] = w
        for k in range(n):
            for i in range(n):
                for j in range(n):
                    matrix[i][j] = min(matrix[i][j], matrix[i][k] + matrix[k][j])
        best = min(best, max(map(max, matrix)))
    return best


class DreamingTest(unittest.TestCase):
    def test_small_forests(self):
        rng = Random(2013)
        for n in range(1, 7):
            for _ in range(6):
                edges = [(v, rng.randrange(v), rng.randrange(1, 9)) for v in range(1, n) if rng.randrange(4)]
                link = rng.randrange(1, 9)
                self.assertEqual(oracle(n, edges, link), exhaustive(n, edges, link), (n, edges, link))

    def test_two_deep_components(self):
        self.assertEqual(21, oracle(4, [(0, 1, 7), (2, 3, 9)], 5))
        self.assertEqual(20, oracle(5, [], 10))

    def test_shapes_within_contest_limits(self):
        for name in SHAPES:
            n, edges, link = forest(name)
            self.assertTrue(1 <= n <= 100_000 and len(edges) < n and 1 <= link <= 10_000)
            self.assertTrue(all(u != v and 0 <= u < n and 0 <= v < n and 1 <= w <= 10_000 for u, v, w in edges))


if __name__ == "__main__":
    unittest.main()
