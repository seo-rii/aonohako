from pathlib import Path
import random
import runpy
import subprocess
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
CORPUS = runpy.run_path(str(HERE.parent / "gce-qualified-judge" / "corpus.py"))


class GraphSolvers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.solvers = []
        for name in ("indexed_heap", "delta_stepping"):
            binary = Path(directory.name) / name
            subprocess.run(["g++", *CORPUS["FLAGS"], HERE / (name + ".cpp"), "-o", binary], check=True)
            cls.solvers.append(binary)

    def check_sums(self, cases):
        for graph in cases:
            expected = CORPUS["shortest_paths"](*graph)
            stdin = " ".join(map(str, graph)) + "\n"
            for binary in self.solvers:
                with self.subTest(solver=binary.name, graph=graph):
                    answer = subprocess.check_output([binary], input=stdin, text=True, timeout=5)
                    self.assertEqual(answer, f"{expected}\n")

    def test_parallel_edges_ties_and_wide_distances(self):
        # n=2 forces all extra arcs to be parallel to cycle arcs. Sparse
        # cycles with huge weights span a large number of empty buckets.
        wide_cycle = (23, 0, 2_147_483_647, 4_294_967_295)
        self.assertGreater(CORPUS["shortest_paths"](*wide_cycle), 2**32)
        self.check_sums([
            (2, 0, 1, 0), (2, 400, 31, 249), (17, 0, 1, 0),
            (37, 1100, 1, 1), (37, 1100, 15, 79),
            (37, 1100, 16, 79), (37, 1100, 17, 79),
            (39, 1800, 257, 4_294_967_295), wide_cycle,
        ])

    def test_random_tiny_graphs_against_queue_relaxation(self):
        rng = random.Random(624917)
        cases = []
        for _ in range(48):
            n = rng.randrange(2, 64)
            cases.append((n, rng.randrange(8 * n + 1),
                          rng.choice((2, 7, 16, 17, 31, 63, 1023, 16384)), rng.getrandbits(32)))
        self.check_sums(cases)


if __name__ == "__main__":
    unittest.main()
