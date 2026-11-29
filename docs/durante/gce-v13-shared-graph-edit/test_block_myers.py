import random
import subprocess
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent


def row_distance(a, b):
    previous = list(range(len(b) + 1))
    for row, left in enumerate(a, 1):
        current = [row]
        for col, right in enumerate(b, 1):
            current.append(min(previous[col] + 1, current[-1] + 1,
                               previous[col - 1] + (left != right)))
        previous = current
    return previous[-1]


class BlockMyers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.binary = Path(directory.name) / "block_myers"
        subprocess.run(["g++", "-std=c++20", "-O2", HERE / "block_myers.cpp", "-o", cls.binary],
                       check=True)

    def check_pair(self, left, right):
        actual = subprocess.check_output([self.binary], input=left + b"\n" + right + b"\n",
                                         timeout=5)
        self.assertEqual(actual, f"{row_distance(left, right)}\n".encode())

    def test_word_boundaries_and_long_carries(self):
        for n in (0, 1, 63, 64, 65, 127, 128, 129, 192, 193):
            repeat = b"a" * n
            striped = (b"abc " * (n // 4 + 1))[:n]
            for left, right in ((repeat, repeat), (repeat, b"b" * n),
                                (b"b" + repeat, repeat), (striped, striped + b"abc"),
                                (striped, striped[::-1])):
                with self.subTest(n=n, left=left[:8], right=right[:8]):
                    self.check_pair(left, right)
        left = b"a" * 257
        self.check_pair(left, left[:63] + b"x" + left[64:127] + b"z" + left[128:])

    def test_asymmetric_and_byte_alphabets(self):
        for left, right in ((b"", b"large string" * 18), (b"one", b"XXonYYe" * 40),
                            (b" a\x00\x80\xff ", b" \xff\x00\x80a "),
                            (b"kitten", b"sitting")):
            self.check_pair(left, right)
            self.check_pair(right, left)

    def test_random_against_row_dp(self):
        rng = random.Random(769291)
        lengths = (0, 1, 8, 31, 63, 64, 65, 93, 127, 128, 129, 145)
        for index in range(72):
            alphabet = rng.choice((b"ab", b"a bcd", b" !01ABxy\x80\xff"))
            left = bytes(rng.choices(alphabet, k=rng.choice(lengths)))
            right = bytes(rng.choices(alphabet, k=rng.choice(lengths)))
            with self.subTest(index=index, left=len(left), right=len(right)):
                self.check_pair(left, right)


if __name__ == "__main__":
    unittest.main()
