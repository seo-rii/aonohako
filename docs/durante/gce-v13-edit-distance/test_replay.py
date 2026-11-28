from fractions import Fraction
import itertools
import unittest

import prepare
import replay


class EditDistancePanels(unittest.TestCase):
    def test_oracle_on_all_short_binary_strings(self):
        corpus = ["".join(bits) for n in range(4) for bits in itertools.product("ab", repeat=n)]
        for a, b in itertools.product(corpus, repeat=2):
            row = list(range(len(b) + 1))
            for i, left in enumerate(a, 1):
                previous, row = row, [i]
                for j, right in enumerate(b, 1):
                    row.append(min(row[-1]+1, previous[j]+1, previous[j-1]+(left != right)))
            self.assertEqual(prepare.bit_distance(a, b), row[-1])

    def test_bounds_keep_pairs_and_add_secondary(self):
        def make(native, estimate):
            return dict(native_ns=native, estimate_ns=estimate)
        first = [make(3, 2), make(4, 4), make(8, 8)]
        combined = replay.calibrate(first, [make(1, 2), make(6, 3)])
        self.assertEqual(combined["point"], (1, 1))
        self.assertEqual(combined["one_reference"], (1, Fraction(3, 2)))
        self.assertEqual(combined["two_references"], (Fraction(1, 2), 2))
        self.assertEqual(replay.classify(10, 1, 2, 20), "AC")
        self.assertEqual(replay.classify(10, 1, 2, 10), "defer")
        self.assertEqual(replay.classify(10, 1, 2, 9), "TLE")

    def test_mixed_truth_cannot_qualify(self):
        self.assertEqual(replay.outcome("mixed", "AC"), "issued_on_native_mixed")
        self.assertEqual(replay.outcome("TLE", replay.unanimous(["TLE", "defer", "TLE"])), "mixed")
