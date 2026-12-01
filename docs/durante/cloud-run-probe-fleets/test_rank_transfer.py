from fractions import Fraction as F
import unittest

from rank_transfer import groups, score


class RankTransferTests(unittest.TestCase):
    def test_disjoint_replacements_and_all_five_slot_sets(self):
        original, = groups()["original"]
        swaps = {tuple(sorted(s)) for s in groups()["single_replacement"]}
        all_sets = set(groups()["all_five_of_twelve"])
        self.assertEqual((len(swaps), len(all_sets)), (35, 792))
        self.assertTrue(swaps < all_sets)
        self.assertTrue(all(len(set(original) - set(s)) == 1 for s in swaps))
        self.assertNotIn(original, swaps)

    def test_rank2_can_pass_or_fail_where_rank3_differs(self):
        values = {"high": list(map(F, (130, 170, 70, 150, 199))),
                  "low": list(map(F, (69, 70, 42, 125, 140)))}
        references = dict.fromkeys(values, 100)
        rank2 = score(values, references, [range(5)], 2)
        self.assertEqual(rank2["misses_by_case"], {"low": 1})
        self.assertEqual(rank2["highest"]["estimate_ns"], (130, 1))
        rank3 = score(values, references, [range(5)], 3)
        self.assertEqual(rank3["misses_by_case"], {"high": 1})
        self.assertEqual(rank3["lowest"]["estimate_ns"], (70, 1))
