import random
import runpy
import subprocess
import tempfile
import unittest
from pathlib import Path


HERE = Path(__file__).resolve().parent
PREVIOUS = HERE.parent / "gce-v13-dynamic-connectivity"
PREVIOUS_SOLVERS = ("rollback", "block_dsu", "search", "rebuild")
NEW_SOLVERS = ("component_labels", "component_scan")


def independent_answers(stdin):
    header, *events = stdin.splitlines()
    n, count = map(int, header.split())
    if len(events) != count:
        raise ValueError("unexpected operation count")
    adj = [set() for _ in range(n)]
    answers = []
    labels = None
    for line in events:
        op, a, b = line.split()
        u, v = int(a) - 1, int(b) - 1
        if not (0 <= u < n and 0 <= v < n):
            raise ValueError("unexpected vertex")
        if op == "+":
            if v in adj[u]:
                raise ValueError("duplicate active edge")
            adj[u].add(v)
            adj[v].add(u)
            labels = None
        elif op == "-":
            adj[u].remove(v)
            if u != v:
                adj[v].remove(u)
            labels = None
        elif op == "?":
            if labels is None:
                labels = [-1] * n
                for start in range(n):
                    if labels[start] != -1:
                        continue
                    labels[start] = start
                    pending = [start]
                    while pending:
                        x = pending.pop()
                        for y in adj[x]:
                            if labels[y] == -1:
                                labels[y] = start
                                pending.append(y)
            answers.append("YES" if labels[u] == labels[v] else "NO")
        else:
            raise ValueError("unknown operation")
    return "".join(x + "\n" for x in answers)


def encode(n, events):
    return f"{n} {len(events)}\n" + "".join(f"{op} {u + 1} {v + 1}\n" for op, u, v in events)


class TreeHoldout(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.build = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.build.cleanup)
        cls.binaries = {}
        for folder, names in ((PREVIOUS, PREVIOUS_SOLVERS), (HERE, NEW_SOLVERS)):
            for name in names:
                binary = Path(cls.build.name) / name
                subprocess.run(["g++", "-std=c++20", "-O2", str(folder / "solvers" / (name + ".cpp")),
                                "-o", binary], check=True)
                cls.binaries[name] = binary

    def match_all(self, stdin, expected):
        for name, exe in self.binaries.items():
            with self.subTest(solver=name):
                run = subprocess.run([exe], input=stdin, text=True, capture_output=True, check=True, timeout=20)
                self.assertEqual(run.stdout, expected)

    def test_four_registered_inputs(self):
        before = runpy.run_path(str(PREVIOUS / "fixtures.py"))["fixtures"]()
        holdout = runpy.run_path(str(HERE / "fixtures_holdout.py"))["fixtures"]()
        self.assertEqual(set(holdout), {"dc-tree"})
        self.assertEqual(len(before), 3)
        self.assertTrue(set(before).isdisjoint(holdout))
        case = holdout["dc-tree"]
        self.assertLess(len(case["stdin"].encode()), 100_000)
        self.assertGreaterEqual(int(case["stdin"].splitlines()[0].split()[1]), 10_000)
        self.assertEqual(set(case["expected_stdout"].splitlines()), {"YES", "NO"})
        for key, item in {**before, **holdout}.items():
            with self.subTest(input=key):
                expected = independent_answers(item["stdin"])
                self.assertEqual(item["expected_stdout"], expected)
                self.match_all(item["stdin"], expected)

    def test_empty_self_loop_cycle_and_reversed_reinsertions(self):
        cases = [
            (1, []),
            (2, [("+", 0, 0), ("-", 0, 0), ("?", 0, 1), ("+", 0, 1), ("+", 1, 1),
                 ("?", 1, 0), ("-", 1, 0), ("?", 0, 1), ("+", 1, 0), ("?", 1, 0),
                 ("-", 1, 1), ("?", 1, 1)]),
            (5, [("+", 0, 1), ("+", 1, 2), ("+", 2, 0), ("+", 2, 3), ("+", 3, 4),
                 ("-", 1, 2), ("?", 1, 4), ("-", 2, 0), ("?", 1, 4), ("+", 1, 2),
                 ("?", 0, 4), ("-", 3, 2), ("?", 0, 4), ("+", 3, 0), ("?", 2, 4)]),
        ]
        for n, events in cases:
            stdin = encode(n, events)
            self.match_all(stdin, independent_answers(stdin))

    def test_random_graphs_across_timeline_boundaries(self):
        rng = random.Random(97030552)
        for n, count in ((2, 33), (5, 63), (8, 65), (13, 169), (19, 513)):
            active, events = set(), []
            for _ in range(count):
                u, v = rng.randrange(n), rng.randrange(n)
                if rng.randrange(5) < 3:
                    edge = tuple(sorted((u, v)))
                    if edge in active:
                        active.remove(edge)
                        op = "-"
                    else:
                        active.add(edge)
                        op = "+"
                else:
                    op = "?"
                events.append((op, u, v))
            stdin = encode(n, events)
            self.match_all(stdin, independent_answers(stdin))


if __name__ == "__main__":
    unittest.main()
