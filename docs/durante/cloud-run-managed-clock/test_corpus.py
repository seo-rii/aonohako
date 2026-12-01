"""Run with python3 -m unittest -v test_corpus. REQUIRE_ALL_VM_RUNTIMES=1 requires every VM."""
from hashlib import sha256
import os
from pathlib import Path
from shutil import which
import subprocess
import tempfile
import unittest

from corpus import generate, generate_panel, SIZES

HERE = Path(__file__).resolve().parent


def tool(variable, default):
    return which(os.environ.get(variable, default))


def answer_exhaustively(problem, data):
    numbers = list(map(int, data.split()[1:]))
    n, rest = numbers[0], numbers[1:]
    if problem == "rank":
        ordered = sorted(rest)
        return sum(sum(ordered[i:]) for i in range(n))
    if problem == "pairs":
        return sum(rest[i] == rest[j] for i in range(n) for j in range(i))
    if problem == "bfs":
        edges = list(zip(rest[1::2], rest[2::2]))
        dist = [None] * n
        dist[0] = 0
        for _ in range(n - 1):
            for u, v in edges:
                if dist[u] is not None and (dist[v] is None or dist[v] > dist[u] + 1):
                    dist[v] = dist[u] + 1
        return sum((i + 1) * (d + 1) for i, d in enumerate(dist) if d is not None)
    if problem == "intervals":
        jobs = list(zip(rest[1::3], rest[2::3], rest[3::3]))
        best = 0
        for mask in range(1 << n):
            selected = sorted(job for i, job in enumerate(jobs) if mask & (1 << i))
            if all(a[1] <= b[0] for a, b in zip(selected, selected[1:])):
                best = max(best, sum(j[2] for j in selected))
        return best
    if problem == "walk":
        todo = [0]
        complete = 0
        while todo:
            i = todo.pop()
            if i == n:
                complete += 1
            else:
                todo.extend(i + k for k in (1, 2, 3) if i + k <= n and rest[i] & (1 << (k - 1)))
        return complete
    raise ValueError(problem)


class CorpusTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.root = Path(cls.temp.name)
        cls.fixtures = cls.root / "inputs"
        cls.cases = generate_panel(cls.fixtures)

    def test_oracles_against_exhaustive_small_problems(self):
        for problem in SIZES:
            for seed in range(10):
                with self.subTest(problem=problem, seed=seed):
                    data, expected = generate(problem, 8, seed)
                    self.assertEqual(int(expected), answer_exhaustively(problem, data) % 1_000_000_007)

    def test_manifest(self):
        self.assertEqual(len(self.cases), 15)
        self.assertEqual(len({case["id"] for case in self.cases}), 15)
        hashes = [sha256((self.fixtures / c["input"]).read_bytes()).hexdigest() for c in self.cases]
        self.assertEqual(hashes, [c["input_sha256"] for c in self.cases])
        self.assertEqual(len(set(hashes)), 15)

    def require(self, key, name):
        command = tool(key, name)
        if command:
            return command
        if os.environ.get("REQUIRE_ALL_VM_RUNTIMES") == "1":
            self.fail(f"missing required executable {name}")
        self.skipTest(f"{name} unavailable")

    def assert_program(self, argv):
        for case in self.cases:
            with self.subTest(case=case["id"]):
                observed = subprocess.run(argv, input=(self.fixtures / case["input"]).read_bytes(),
                                          capture_output=True, timeout=90)
                self.assertEqual(observed.returncode, 0, observed.stderr.decode(errors="replace"))
                self.assertEqual(observed.stdout, case["expected"].encode())

    def test_java(self):
        javac = self.require("JAVAC", "javac")
        java = self.require("JAVA", "java")
        subprocess.run([javac, "--release", "17", "-d", self.root, HERE / "Main.java"], check=True)
        self.assert_program([java, "-cp", self.root, "Main"])

    def test_erlang(self):
        erl = self.require("ERL", "erl")
        argv = [erl, "+S", "1:1", "+SDcpu", "1", "+SDio", "1", "-noshell"]
        compile_source = ('case compile:file("vm_suite.erl", [report,{outdir,hd(init:get_plain_arguments())}]) '
                          'of {ok,vm_suite} -> halt(0); _ -> halt(1) end.')
        subprocess.run([*argv, "-eval", compile_source, "-extra", self.root], cwd=HERE, check=True)
        self.assert_program([*argv, "-pa", self.root, "-s", "vm_suite", "main", "-s", "erlang", "halt"])

    def test_pypy(self):
        self.assert_program([self.require("PYPY3", "pypy3"), HERE / "solve.py"])

    def test_node(self):
        self.assert_program([self.require("NODE", "node"), HERE / "solve.js"])


if __name__ == "__main__":
    unittest.main()
