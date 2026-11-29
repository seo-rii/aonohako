import random
import subprocess
import tempfile
import unittest
from pathlib import Path

from fixtures import cases

HERE = Path(__file__).resolve().parent
SOLVERS = ("binary_lifting", "block_jumps", "cycles", "pointer")


def walk(edges, start, steps):
    seen = {}
    route = []
    vertex = start
    while vertex not in seen:
        seen[vertex] = len(route)
        route.append(vertex)
        vertex = edges[vertex]
    if steps < len(route):
        return route[steps]
    entry = seen[vertex]
    return route[entry + (steps - entry) % (len(route) - entry)]


class SuccessorSolvers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.build = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.build.cleanup)
        for solver in SOLVERS:
            subprocess.run(["g++", "-std=c++20", "-O2", str(HERE / "solvers" / (solver + ".cpp")),
                            "-o", str(Path(cls.build.name) / solver)], check=True)

    def assert_graph(self, edges, queries):
        stdin = f"{len(edges)} {len(queries)}\n" + " ".join(str(v + 1) for v in edges) + "\n"
        stdin += "".join(f"{u + 1} {k}\n" for u, k in queries)
        expected = "".join(f"{walk(edges, u, k) + 1}\n" for u, k in queries)
        for solver in SOLVERS:
            with self.subTest(solver=solver, order=len(edges)):
                run = subprocess.run([Path(self.build.name) / solver], input=stdin, text=True,
                                     capture_output=True, check=True, timeout=10)
                self.assertEqual(run.stdout, expected)

    def test_zero_steps_empty_queries_and_uint64_limit(self):
        self.assert_graph([0], [])
        sizes = [0, 1, 2, 3, 127, 128, 129, (1 << 63), (1 << 64) - 1]
        for graph in ([0], [1, 2, 0, 4, 1, 1, 6], [1, 2, 3, 4, 4]):
            self.assert_graph(graph, [(v, k) for v in range(len(graph)) for k in sizes])

    def test_independent_graphs(self):
        rng = random.Random(891320)
        for size in (2, 3, 7, 16, 63, 128, 513):
            for _ in range(4):
                graph = [rng.randrange(size) for _ in range(size)]
                queries = [(rng.randrange(size), k) for k in
                           (0, 1, 2, 127, 128, 129, size, size + 1, rng.getrandbits(64))]
                self.assert_graph(graph, queries)

    def test_registered_answers_against_edge_traversal(self):
        for item in cases().values():
            header, edge_row, *rows = item["stdin"].splitlines()
            n, q = map(int, header.split())
            edges = [int(x) - 1 for x in edge_row.split()]
            answers = list(map(int, item["expected_stdout"].splitlines()))
            self.assertEqual((len(edges), len(rows), len(answers)), (n, q, q))
            for index in sorted({0, 1, 2, 3, q - 1, *range(17, q, 97)}):
                start, steps = map(int, rows[index].split())
                vertex = start - 1
                for _ in range(steps):
                    vertex = edges[vertex]
                self.assertEqual(vertex + 1, answers[index])


if __name__ == "__main__":
    unittest.main()
