"""Compare new independent oracles with exact brute force on small instances."""
import json
import os
from pathlib import Path
import subprocess
import unittest

from make_panel import interval_answer, lis_answer, numbers


class PanelTest(unittest.TestCase):
    def test_lis_against_quadratic(self):
        for mod in (1,3,15,100):
            gen = numbers(53)
            values = [(next(gen) >> 8) % mod for _ in range(32)]
            lengths = []
            for i,v in enumerate(values):
                lengths.append(1+max([lengths[j] for j in range(i) if values[j]<v], default=0))
            self.assertEqual(lis_answer(32,mod,53),max(lengths))

    def test_intervals_against_subsets(self):
        for horizon in (1,5,17):
            gen = numbers(917)
            jobs = []
            for _ in range(10):
                a = (next(gen) >> 5) % horizon
                b = a + 1 + (next(gen) >> 5) % 3
                weight = 1 + (next(gen) >> 5) % 1000
                jobs.append((a,b,weight))
            best = 0
            for mask in range(1 << len(jobs)):
                used = sorted(j for i,j in enumerate(jobs) if mask & (1 << i))
                if all(left[1]<=right[0] for left,right in zip(used,used[1:])):
                    best = max(best,sum(w for _,_,w in used))
            self.assertEqual(interval_answer(10,horizon,3,917),best)

    @unittest.skipUnless(os.environ.get("BALANCED_CLOCK_PANEL"), "set BALANCED_CLOCK_PANEL to test the sealed submissions")
    def test_submissions(self):
        folder = Path(os.environ["BALANCED_CLOCK_PANEL"])
        panel = json.loads((folder/"panel.json").read_bytes())
        self.assertEqual(len({c["case"] for c in panel["cases"]}),20)
        for c in panel["cases"]:
            with self.subTest(case=c["case"]):
                if c["language"] == "PYPY3" and not Path(c["command"][0]).exists():
                    self.skipTest("PyPy executions are checked in the Cloud Run base image")
                r = subprocess.run(c["command"],cwd=folder,input=c["stdin"].encode(),capture_output=True,
                                   check=True,timeout=30)
                self.assertEqual((r.stdout,r.stderr),(c["expected_stdout"].encode(),b""))
