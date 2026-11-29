import random
import runpy
import subprocess
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
fixtures = runpy.run_path(str(HERE / "fixtures.py"))["fixtures"]
SOLVERS = ("rollback", "block_dsu", "search", "rebuild")


def reachable(adj, start, end):
    seen = {start}
    todo = [start]
    while todo:
        v = todo.pop()
        if v == end:
            return True
        for w in adj[v]:
            if w not in seen:
                seen.add(w)
                todo.append(w)
    return False


def encode(n, ops):
    return f"{n} {len(ops)}\n" + "".join(f"{op} {u + 1} {v + 1}\n" for op, u, v in ops)


class Connectivity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.build = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.build.cleanup)
        for name in SOLVERS:
            subprocess.run(["g++", "-std=c++20", "-O2", str(HERE / "solvers" / (name + ".cpp")),
                            "-o", str(Path(cls.build.name) / name)], check=True)

    def check_solvers(self, stdin, answers):
        for name in SOLVERS:
            with self.subTest(solver=name):
                run = subprocess.run([Path(self.build.name) / name], input=stdin, text=True,
                                     capture_output=True, check=True, timeout=20)
                self.assertEqual(run.stdout.splitlines(), answers)
                self.assertEqual(run.stdout, "".join(v + "\n" for v in answers))

    def update_edge(self, adj, op, u, v):
        if op == "+":
            self.assertNotIn(v, adj[u])
            adj[u].add(v)
            adj[v].add(u)
        else:
            self.assertEqual(op, "-")
            adj[u].remove(v)
            if u != v:
                adj[v].remove(u)

    def check_queries(self, n, ops):
        adj = [set() for _ in range(n)]
        answers = []
        for op, u, v in ops:
            if op == "?":
                answers.append("YES" if reachable(adj, u, v) else "NO")
            else:
                self.update_edge(adj, op, u, v)
        self.check_solvers(encode(n, ops), answers)

    def test_empty_self_cycles_and_reopened_edges(self):
        self.check_queries(5, [])
        self.check_queries(1, [("?", 0, 0)])
        self.check_queries(4, [("?", 1, 3), ("+", 0, 1), ("+", 1, 2), ("+", 2, 0),
                               ("-", 2, 1), ("?", 1, 2), ("-", 0, 2), ("?", 1, 2),
                               ("+", 1, 2), ("+", 0, 3), ("?", 2, 3), ("-", 1, 0),
                               ("?", 3, 1), ("?", 2, 2), ("-", 3, 0)])

    def test_remove_self_loop_and_reinsert_reversed_edge(self):
        self.check_queries(2, [("+", 0, 0), ("?", 0, 1), ("-", 0, 0), ("+", 0, 1),
                               ("?", 1, 0), ("+", 1, 1), ("-", 1, 0), ("?", 1, 0),
                               ("+", 1, 0), ("?", 0, 1), ("-", 1, 1), ("?", 1, 1)])

    def test_arbitrary_small_graphs(self):
        rng = random.Random(567982)
        for n in (2, 4, 7, 25):
            edges = [(u, v) for u in range(n) for v in range(u)]
            active = set()
            ops = []
            for _ in range(400):
                if rng.randrange(10) < 6:
                    a, b = rng.choice(edges)
                    edge = (a, b)
                    if edge in active:
                        op = "-"
                        active.remove(edge)
                    else:
                        op = "+"
                        active.add(edge)
                    if rng.getrandbits(1):
                        a, b = b, a
                    ops.append((op, a, b))
                else:
                    ops.append(("?", rng.randrange(n), rng.randrange(n)))
            self.check_queries(n, ops)

    def test_registered_answer_bytes_and_independent_connectivity(self):
        samples = fixtures()
        self.assertEqual(samples["dc-ordered"]["expected_stdout"], samples["dc-shuffled"]["expected_stdout"])
        self.assertNotEqual(samples["dc-ordered"]["stdin"], samples["dc-shuffled"]["stdin"])
        for key, item in samples.items():
            with self.subTest(input=key):
                stdin = item["stdin"]
                self.assertLess(len(stdin.encode()), 100_000)
                header, *lines = stdin.splitlines()
                n, q = map(int, header.split())
                self.assertEqual(q, len(lines))
                adj = [set() for _ in range(n)]
                answers = item["expected_stdout"].splitlines()
                self.assertEqual(set(answers), {"YES", "NO"})
                query = 0
                for line in lines:
                    op, a, b = line.split()
                    u, v = int(a) - 1, int(b) - 1
                    self.assertTrue(0 <= u < n and 0 <= v < n)
                    if op != "?":
                        self.update_edge(adj, op, u, v)
                    else:
                        if query < 7 or query % 37 == 0 or query + 1 == len(answers):
                            self.assertEqual(answers[query], "YES" if reachable(adj, u, v) else "NO")
                        query += 1
                self.assertEqual(query, len(answers))
                self.check_solvers(stdin, answers)


if __name__ == "__main__":
    unittest.main()
