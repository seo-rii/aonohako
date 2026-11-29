from fractions import Fraction
from pathlib import Path
import subprocess
import tempfile
import unittest

import prepare
from replay import ample_intervals, registered


class ShortestPathsTests(unittest.TestCase):
    def test_radix_heap_against_queue_relaxation(self):
        # Unit edges exercise equal keys. Wider ranges force redistribution
        # across buckets. Dense graphs generate stale tentative distances.
        with tempfile.TemporaryDirectory() as root:
            exe = Path(root)/"Main"
            subprocess.run(["g++",*prepare.corpus["FLAGS"],prepare.HERE/"radix.cpp","-o",exe],check=True)
            for n,extra,cost in ((2,0,1),(19,0,256),(45,1300,4),(63,320,1023),(75,2000,16384)):
                for seed in (1,303217,4294967295):
                    with self.subTest(n=n,extra=extra,cost=cost,seed=seed):
                        data = f"{n} {extra} {cost} {seed}\n"
                        expected = prepare.corpus["shortest_paths"](n,extra,cost,seed)
                        self.assertEqual(subprocess.check_output([exe],input=data,text=True),f"{expected}\n")

    def test_integer_cutoffs_handle_equality_and_all_samples(self):
        self.assertEqual(ample_intervals([(4_000_000,6_000_000),(5_000_000,7_000_000)],Fraction(1),Fraction(2)),
                         {"false_tle":[5,5]})
        self.assertEqual(ample_intervals([(10_000_000,4_000_000),(9_000_000,3_000_000)],Fraction(1),Fraction(2)),
                         {"false_ac":[8,8]})
        self.assertEqual(ample_intervals([(4_000_000,4_000_000)],Fraction(1),Fraction(1)), {})

    def test_distinct_graphs_and_held_out_implementation(self):
        plan,_,_ = registered()
        self.assertEqual(len({d["stdin"] for d in plan["inputs"].values()}),2)
        self.assertEqual(set(plan["binaries"]),{"block8","block2048","ordered_set","radix"})


if __name__ == "__main__":
    unittest.main()
