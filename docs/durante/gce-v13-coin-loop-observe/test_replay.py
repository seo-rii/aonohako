"""Freeze the study's input-to-executable join and source of each timing feature."""
import unittest

from replay import MODELS, loop_forecasts, registration, summarize
from observe_panel import schedule


class PublicCoinLoops(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan, cls.reg = registration()

    def test_two_boot_schedule_and_exact_identity_join(self):
        p = self.plan
        for phase in ("primary", "repeat"):
            rows = [(rep, tuple(cell), arm) for rep,cell,arm in schedule(p, phase)]
            self.assertEqual(len(rows), 108)
            self.assertEqual(len(set(rows)), 108)
        self.assertEqual(len(self.reg["request_sha256"]), 18)
        for solver, site in p["site_models"].items():
            self.assertEqual(p["binaries"][solver], site["elf_sha256"])

    def test_loop_counts_and_live_work(self):
        p = self.plan
        case = "loop-small-dense"
        sample = dict(cycles_x16=1600, bytes=100)
        changed = dict(cycles_x16=16000, bytes=10000)
        for solver in p["solvers"]:
            first = loop_forecasts(p,case,solver,sample)
            second = loop_forecasts(p,case,solver,changed)
            self.assertEqual(first["binary_hot"], second["binary_hot"])
            if solver == "bundles":
                self.assertEqual(first["binary_hot"], first["binary_work_hot"])
                self.assertEqual(first, second)
            else:
                self.assertGreater(second["binary_work_hot"], first["binary_work_hot"])
                offset, work, _ = p["site_models"][solver]["binary_work_hot"]
                self.assertAlmostEqual(first["binary_work_hot"], offset+work*(100*p["fitted"]["cycles"]+100*p["fitted"]["bytes"]))

    def test_unavailable_report_censors_all_four_forecasts(self):
        p = self.plan
        pairs = {}
        for rep, (case, solver), arm in schedule(p,"primary"):
            sample = dict(elapsed_ns=3, native_primary_ns=2 if arm=="native" else 4)
            if arm == "observe":
                sample["forecast_ns"] = dict.fromkeys(MODELS, 2)
            pairs[case,solver,rep,arm] = sample
        pairs["loop-small-dense","bundles",2,"observe"] = dict(elapsed_ns=3,native_primary_ns=4,unavailable="incomplete")
        boot = summarize(p,pairs,MODELS)
        self.assertEqual(boot["complete_cells"],17)
        self.assertEqual(boot["observation_samples"],53)
        for model in MODELS:
            self.assertEqual(boot["overall"][model]["cases"],17)
            self.assertEqual(boot["overall"][model]["within_20_percent"],17)
            self.assertEqual(boot["by_solver"]["bundles"][model]["cases"],5)
