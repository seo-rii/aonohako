"""Cross-check the common operator on every eligible measured fleet, case and triplet."""
from itertools import product
import json
from pathlib import Path
from statistics import median
import unittest

from estimate import LABELS, estimate


class CommonClockTest(unittest.TestCase):
    def test_all_actual_fleets(self):
        folder=Path(__file__).resolve().parent/"evidence"
        cohorts={c:[] for c in LABELS}
        samples={}
        for host in folder.iterdir():
            ident=json.loads((host/"identity.json").read_bytes())
            if ident["cpu_model"] not in cohorts:continue
            cohorts[ident["cpu_model"]].append(host.name)
            cases={}
            with (host/"trials.jsonl").open() as f:
                for r in map(json.loads,f):cases.setdefault(r["case"],[]).append(r)
            samples[host.name]=cases
        total=0
        for fleet in product(*cohorts.values()):
            for name in samples[fleet[0]]:
                for i in (0,3):
                    per_host=[samples[h][name][i:i+3] for h in fleet]
                    rows=sum(per_host,[])
                    expected=median(median(r["cpu_ns"] for r in group) for group in per_host)
                    self.assertEqual(estimate(rows)["cpu_ns"],expected)
                    total+=1
        self.assertEqual(total,720)
        with self.assertRaises(ValueError):
            estimate(rows[:-1])
        with self.assertRaises(ValueError):
            estimate([dict(rows[0],input_sha256="0"*64)]+rows[1:])
        with self.assertRaises(ValueError):
            estimate([rows[1]]+rows[1:])
