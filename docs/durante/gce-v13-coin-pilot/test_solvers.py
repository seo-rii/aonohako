from collections import deque
from pathlib import Path
import random
import subprocess
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
FLAGS = ["-std=c++20", "-O2", "-static", "-s", "-Wl,--build-id=none"]


def shortest_path(target, coins):
    pending = deque([(0, 0)])
    visited = {0}
    while pending:
        amount, count = pending.popleft()
        if amount == target:
            return count
        for coin in coins:
            next_amount = amount + coin
            if next_amount <= target and next_amount not in visited:
                visited.add(next_amount)
                pending.append((next_amount, count + 1))
    return -1


class CoinSolvers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        build = tempfile.TemporaryDirectory()
        cls.addClassCleanup(build.cleanup)
        cls.executables = []
        for name in ("bundles", "residue"):
            exe = Path(build.name) / name
            subprocess.run(["g++", *FLAGS, HERE / (name + ".cpp"), "-o", exe], check=True)
            cls.executables.append(exe)

    def check_cases(self, cases):
        for target, coins in cases:
            expected = shortest_path(target, coins)
            body = f"{target} {len(coins)}\n" + " ".join(map(str, coins)) + "\n"
            for exe in self.executables:
                with self.subTest(solver=exe.name, target=target, coins=coins):
                    output = subprocess.check_output([exe], input=body, text=True, timeout=3)
                    self.assertEqual(output, f"{expected}\n")

    def test_small_targets_and_representatives(self):
        self.check_cases([
            (0, [1, 2]), (1, [3, 4]), (43, [6, 9, 20]), (11, [4, 6]),
            (54, [9, 6, 6]), (12, [1, 9, 10]), (18, [8, 9, 10]),
            (63, [1, 4, 6]), (64, [1]), (65, [2, 5]), (251, [41, 38, 13]),
            (121, [1, 2_147_483_647, 21, 21]), (34, [17]),
        ])

    def test_random_against_breadth_first_oracle(self):
        rng = random.Random(731967)
        self.check_cases((rng.randrange(501), [rng.randint(1, 65) for _ in range(rng.randint(1, 8))])
                         for _ in range(64))


if __name__ == "__main__":
    unittest.main()
