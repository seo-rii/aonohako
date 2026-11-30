"""Keep external native references, diagnostic authority and eligibility distinct."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest

from calibration_support import SHARED_HULL, shared_interpolation
from observe_panel import environment, schedule
from prepare_observe import HERE, read
from replay_observe import estimate_response, prices, registration, summarize


class CoinObservations(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan, _ = registration(None)
        cls.observed = {}
        for boot in ("primary", "repeat"):
            with tarfile.open(HERE/"evidence"/(boot+".tar.gz")) as raw:
                cls.observed[boot] = [row for row in map(json.loads, raw.extractfile("output/trials.jsonl"))
                                      if row["arm"] == "observe"]
        cls.response = cls.observed["primary"][0]["result"]

    def test_counter_scope_and_pricing(self):
        p=self.plan
        report=dict(instructions=23,rep_bytes=3,latency_bound={"cycles_x16":176},memory_operand_bytes={"bytes":105})
        forecasts=prices(p,report)
        self.assertEqual(forecasts["public_prices"],12)
        self.assertAlmostEqual(forecasts["shared"],1_312_572.9702073713+11*0.11420801453290937+105*0.058124731279891394)
        for arm in p["arms"]:
            env=environment(p,arm)
            self.assertEqual(env["AONOHAKO_DURANTE_JUDGE_AUTO"],"off")
            self.assertEqual(env["AONOHAKO_DURANTE_LATENCY_BOUND"],"v1" if arm=="observe" else "off")
            self.assertEqual(env["AONOHAKO_DURANTE_MEMORY_OPERAND_BYTES"],env["AONOHAKO_DURANTE_LATENCY_BOUND"])

    def test_estimate_all_archived_responses(self):
        published = read("results.json")["boots"]
        count = 0
        for boot, rows in self.observed.items():
            cells = {(c["case"], c["solver"]): c for c in published[boot]["cells"]}
            for row in rows:
                forecast = estimate_response(self.plan, row["result"])
                expected = cells[tuple(row["cell"])]["observation_samples"][row["rep"]]["forecast_ns"]
                self.assertEqual(forecast, dict(authority="diagnostic_only", model_reference=self.plan["durante_freeze"],
                                                forecast_ns=expected))
                count += 1
        self.assertEqual(count, 72)

    def test_calibration_polygon_includes_its_boundary(self):
        for point in SHARED_HULL:
            self.assertTrue(shared_interpolation(*point))
        # Integer midpoint on an oblique edge. One more byte crosses that edge.
        self.assertTrue(shared_interpolation(542178, 389138))
        self.assertFalse(shared_interpolation(542178, 389139))
        self.assertFalse(shared_interpolation(2**64 - 1, 2**64 - 1))

    def test_strict_mode_on_both_public_panels(self):
        other = HERE.parent / "gce-v13-coin-loop-observe" / "evidence"
        old_outside = {("coins-mixed", "frontier"), ("coins-modular", "bundles")}
        new_outside = {("loop-small-modular", "bundles"), ("loop-large-modular", "bundles"),
                       ("loop-large-dense", "frontier"), ("loop-large-cluster", "frontier")}
        for boot, original in self.observed.items():
            with tarfile.open(other / (boot + ".tar.gz")) as raw:
                new = [row for row in map(json.loads, raw.extractfile("output/trials.jsonl")) if row["arm"] == "observe"]
            for rows, outside in ((original, old_outside), (new, new_outside)):
                for r in rows:
                    with self.subTest(boot=boot, cell=r["cell"], rep=r["rep"]):
                        if tuple(r["cell"]) in outside:
                            with self.assertRaisesRegex(ValueError, "outside the shared calibration hull"):
                                estimate_response(self.plan, r["result"], require_shared_interpolation=True)
                        else:
                            self.assertEqual(estimate_response(self.plan, r["result"], require_shared_interpolation=True),
                                             estimate_response(self.plan, r["result"]))

    def test_strict_cli_exits_without_prices_on_extrapolation(self):
        command = [sys.executable, "-B", str(HERE / "replay_observe.py"), "--require-shared-interpolation"]
        alone = subprocess.run(command, capture_output=True)
        self.assertEqual(alone.returncode, 2)
        self.assertIn(b"requires --estimate-response", alone.stderr)
        inputs = {tuple(r["cell"]): r["result"] for r in self.observed["primary"]}
        args = [*command, "--estimate-response", "-"]
        inside = inputs["coins-stepped", "bundles"]
        self.assertEqual(json.loads(subprocess.check_output(args, input=json.dumps(inside).encode())),
                         estimate_response(self.plan, inside))
        outside = inputs["coins-modular", "bundles"]
        run = subprocess.run(args, input=json.dumps(outside).encode(), capture_output=True)
        self.assertEqual((run.returncode, run.stdout), (2, b""))
        self.assertIn(b"outside the shared calibration hull", run.stderr)

    def test_native_output_sources_and_exact_public_rounding(self):
        response = deepcopy(self.response)
        obs = response["work_measurement_observation"]
        report = obs["report"]
        report.update(instructions=23, rep_bytes=3, rep_entries=1,
                      rep_breakdown=dict(version=1, movs_entries=1, movs_bytes=3, stos_entries=0, stos_bytes=0),
                      latency_bound=dict(version=1, cycles_x16=176), memory_operand_bytes=dict(version=1, bytes=0))
        expected = dict(shared=1_312_572.9702073713+11*0.11420801453290937, public_prices=12)
        response["status"] = "Wrong Answer"
        for source in ("stdout", "spj", "file_output"):
            response["verdict_source"] = source
            self.assertEqual(estimate_response(self.plan, response)["forecast_ns"], expected)
        response.update(status="Time Limit Exceeded", verdict_source="cpu_time_cgroup_final")
        response.pop("exit_code")
        obs["output_check"] = "expected_output"
        self.assertEqual(estimate_response(self.plan, response)["forecast_ns"], expected)

    def test_reject_incompatible_response(self):
        obs = "work_measurement_observation."
        report = obs+"report."
        # None removes a required field. Some invalid JSON numbers compare equal to integers in Python.
        bad = {
            "work_measurement_observation": None, "work_measurements": [], "work_measurement_judgment": {},
            "verdict_source": "wall_timeout", "exit_code": False, "status": "Runtime Error",
            obs+"state": "unavailable", obs+"authority": "judgment", obs+"version": True, obs+"steps": [],
            obs+"report": [], obs+"output_check": "expected_output", obs+"stdin_sha256": "xx",
            report+"installation.client_sha256": "wrong", report+"installation.runtime_patch_sha256": None,
            report+"installation.unchanged_before_after": False, report+"family": "rust",
            report+"engine_profile": "v10", report+"cpuid_profile": None, report+"runtime_determinism": "other",
            report+"complete": False, report+"schema": True, report+"signals_observed": False,
            report+"quality": "signals_observed", report+"processes": 2,
            report+"measurement_contract.trusted_verdict_eligible": 0, report+"reason": "interrupted",
            report+"instructions": 1.0, report+"latency_bound": None, report+"latency_bound.cycles_x16": 3,
            report+"rep_entries": -1, report+"rep_breakdown.stos_entries": False, report+"rep_bytes": 2**64,
            report+"memory_operand_bytes": None, report+"memory_operand_bytes.bytes": -1,
        }
        for path, replacement in bad.items():
            with self.subTest(path=path):
                response = deepcopy(self.response)
                target = response
                *parents, field = path.split(".")
                for parent in parents:
                    target = target[parent]
                if replacement is None:
                    target.pop(field)
                else:
                    target[field] = replacement
                with self.assertRaises(ValueError):
                    estimate_response(self.plan, response)

    def test_cli_file_stdin_and_invalid_input(self):
        command = [sys.executable, "-B", str(HERE/"replay_observe.py"), "--estimate-response"]
        raw = json.dumps(self.response).encode()
        expected = estimate_response(self.plan, self.response)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"response.json"
            path.write_bytes(raw)
            self.assertEqual(json.loads(subprocess.check_output([*command, str(path)], cwd=tmp)), expected)
        self.assertEqual(json.loads(subprocess.check_output([*command, "-"], input=raw)), expected)
        duplicate = raw.replace(b'"version": 1', b'"version": 2, "version": 1', 1)
        for invalid in (b"{", b"{}", b"null", b'{"result":{}}', duplicate):
            run = subprocess.run([*command, "-"], input=invalid, capture_output=True)
            self.assertNotEqual(run.returncode, 0)
            self.assertEqual(run.stdout, b"")
            self.assertIn(b"cannot estimate response", run.stderr)

    def test_independent_control_and_missing_sample(self):
        p=self.plan
        paired={}
        for rep,cell,arm in schedule(p,"primary"):
            key=(*cell,rep,arm)
            r=dict(elapsed_ns=10,native_primary_ns=100 if arm=="native" else 120)
            if arm=="observe":
                r["forecast_ns"]=dict(shared=100,public_prices=160)
            paired[key]=r
        c=summarize(p,paired)
        self.assertEqual(c["overall"]["shared"]["within_20_percent"],12)
        self.assertEqual(c["overall"]["public_prices"]["within_20_percent"],0)
        first=c["cells"][0]
        self.assertEqual(first["signed_relative_error"]["shared"],0)
        self.assertAlmostEqual(first["relative_to_observation_primary"]["shared"],100/120-1)
        k=first["case"],first["solver"],1,"observe"
        paired[k].pop("forecast_ns")
        paired[k]["unavailable"]="incomplete report"
        c=summarize(p,paired)
        self.assertEqual((c["complete_cells"],c["observation_samples"]),(11,35))
        self.assertEqual(c["overall"]["shared"]["cases"],11)
        self.assertEqual(c["cells"][0]["unavailable_reasons"],["incomplete report"])
