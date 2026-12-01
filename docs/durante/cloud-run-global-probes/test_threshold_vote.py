from collections import Counter
from dataclasses import replace
from fractions import Fraction
from itertools import product
import json
from pathlib import Path
from statistics import median
import subprocess
import sys
import tempfile
import unittest

from clock_model import Calibration, calibrate, estimate, selected_workers
from evaluate import read_all
from threshold_vote import BoundResult, RunRequest, TimingUnavailable, _receipt_vote, decide

HERE = Path(__file__).resolve().parent
NATIVE = HERE.parent / "cloud-run-native-cutoffs"
PROFILE = [Calibration(i, Fraction(1), Fraction(1)) for i in range(12)]


def completed(cpu_ns, status="Accepted"):
    return dict(status=status, verdict_source="stdout", exit_code=0, cpu_time_ns=cpu_ns,
                cpu_accounting=dict(selected_source="wait_rusage", wait_target_ns=cpu_ns))


def timeout(cpu_ns):
    return dict(status="Time Limit Exceeded", verdict_source="cpu_time", reason="cpu time limit exceeded",
                cpu_time_ns=cpu_ns, cpu_accounting=dict(selected_source="wait_rusage", wait_target_ns=cpu_ns))


class ThresholdTest(unittest.TestCase):
    def test_exact_rounding_and_equality(self):
        scale = Fraction(3, 2)
        # The normalized threshold corresponds to raw 1,000,001 ns, so a
        # 1-ms floor would stop a run that meets the normalized threshold.
        limit = scale * 1_000_001
        profile = [replace(w, scale=scale) for w in reversed(PROFILE)]
        for result, expected in [(completed(1_000_001, "Wrong Answer"), True),
                                 (completed(1_000_002), False), (timeout(2_000_001), False)]:
            calls = []

            def launch(req):
                calls.append(req)
                return BoundResult(req, result)

            decision = decide(profile, limit, launch)
            self.assertEqual(decision.within_limit, expected)
            self.assertEqual(decision.launches, 6)
            self.assertEqual(calls, [RunRequest(i, j, 2) for i in range(3) for j in range(2)])
        calls = []
        def equal_ms(req):
            calls.append(req.raw_limit_ms)
            return BoundResult(req, completed(1_000_000))
        self.assertTrue(decide(profile, 1_500_000, equal_ms).within_limit)
        self.assertEqual(calls, [1] * 6)

    def test_numeric_cli_and_sequential_api_choose_the_same_ranked_or_enrolled_fleet(self):
        # Supply profiles in a third order. The ranked slots are 11..7 and
        # enrolled slots 0..4. A common raw time exposes the different scales.
        profile = [Calibration(i, Fraction(i + 1), Fraction(12 - i)) for i in range(12)]
        profile = profile[4:] + profile[:4]
        times = {i: [1_000_000] * 3 for i in range(12)}
        threshold = 6_000_000
        with tempfile.TemporaryDirectory() as scratch:
            d = Path(scratch)
            data = dict(schema=1, workers=[dict(slot=w.slot, scale=w.scale.as_integer_ratio(),
                                                dispersion=w.dispersion.as_integer_ratio()) for w in profile])
            (d / "profile.json").write_text(json.dumps(data))
            (d / "samples.json").write_text(json.dumps(times))
            cli = [sys.executable, "-B", str(HERE / "clock_model.py"), "estimate",
                   str(d / "profile.json"), str(d / "samples.json")]
            for mode, expected, slots in [("ranked", 10_000_000, [11, 10, 9]), ("enrolled", 3_000_000, [0, 1, 2])]:
                seen = []
                def launch(req):
                    seen.append(req.slot)
                    return BoundResult(req, completed(1_000_000))
                with self.subTest(mode=mode):
                    self.assertEqual(estimate(profile, times, selection=mode), expected)
                    decision = decide(profile, threshold, launch, selection=mode)
                    self.assertEqual(decision.within_limit, expected <= threshold)
                    self.assertEqual(seen, [s for s in slots for _ in range(2)])
                    args = [*cli, "--selection", mode]
                    self.assertEqual(json.loads(subprocess.check_output(args))["exact_ns"], [expected, 1])
            self.assertEqual(json.loads(subprocess.check_output(cli))["exact_ns"], [10_000_000, 1])
            with self.assertRaises(ValueError):
                decide(profile, threshold, lambda _: self.fail("unknown selection launched a worker"), selection="fastest")

    def test_enrolling_only_five_workers_reproduces_registered_first_five(self):
        reg, reference, workers, _ = read_all(HERE / "evidence")
        controls = reg["control_keys"]
        targets = [reference[k] for k in controls]
        probes = [[w[k] for k in controls] for w in workers]
        five = calibrate(targets, probes[:5], selection="enrolled")
        twelve = calibrate(targets, probes, selection="enrolled")
        self.assertEqual(five, selected_workers(twelve, selection="enrolled"))
        for case in reg["holdout_keys"]:
            times = {i: w[case] for i, w in enumerate(workers[:5])}
            limit = median(reference[case])
            decisions = []
            for profile in [five, twelve]:
                seen = []
                def launch(req):
                    seen.append(req)
                    cpu_ns = times[req.slot][req.repetition]
                    guard = req.raw_limit_ms * 1_000_000
                    result = completed(cpu_ns) if cpu_ns <= guard else timeout(guard + 1)
                    return BoundResult(req, result)
                numeric = estimate(profile, times, selection="enrolled")
                decision = decide(profile, limit, launch, selection="enrolled")
                self.assertEqual(decision.within_limit, numeric <= limit)
                decisions.append((numeric, decision, seen))
            self.assertEqual(*decisions, msg=case)

        with self.assertRaises(ValueError):
            calibrate(targets, probes[:5])
        with self.assertRaises(ValueError):
            decide(five, 1, lambda _: self.fail("ranked clock launched without 12 worker profiles"))
        with self.assertRaises(ValueError):
            selected_workers(five, 12, selection="enrolled")
        with self.assertRaises(ValueError):
            selected_workers(twelve[1:6], selection="enrolled")
        for count in (4, 6):
            with self.subTest(count=count), self.assertRaises(ValueError):
                calibrate(targets, probes[:count], selection="enrolled")
        with self.assertRaises(ValueError):
            estimate(five, dict.fromkeys(range(6), [1, 1, 1]), selection="enrolled")

        with tempfile.TemporaryDirectory() as scratch:
            d = Path(scratch)
            cli = [sys.executable, "-B", str(HERE / "clock_model.py")]
            (d / "boot.json").write_text(json.dumps(dict(reference=targets, workers=probes[:5])))
            cmd = [*cli, "calibrate", str(d / "boot.json")]
            self.assertEqual(subprocess.run(cmd, capture_output=True).returncode, 2)
            calibrated = subprocess.check_output([*cmd, "--selection", "enrolled"])
            self.assertEqual([r["slot"] for r in json.loads(calibrated)["workers"]], list(range(5)))
            (d / "profile.json").write_bytes(calibrated)
            (d / "samples.json").write_text(json.dumps(times))
            cmd = [*cli, "estimate", str(d / "profile.json"), str(d / "samples.json")]
            self.assertEqual(subprocess.run(cmd, capture_output=True).returncode, 2)
            report = json.loads(subprocess.check_output([*cmd, "--selection", "enrolled"]))
            self.assertEqual(Fraction(*report["exact_ns"]), numeric)

    def test_rejects_uncertain_receipts_and_stale_launches(self):
        req = RunRequest(3, 1, 2)
        cpu_ns = 1_700_000
        for bad in [None, {}, dict(status="Runtime Error"), dict(completed(cpu_ns), exit_code=1),
                    dict(completed(cpu_ns), exit_code=False), dict(completed(cpu_ns), status="Memory Limit Exceeded"),
                    dict(completed(cpu_ns), verdict_source="checker"), dict(completed(cpu_ns), cpu_time_ns=float(cpu_ns)),
                    completed(0), dict(completed(cpu_ns), cpu_accounting={}),
                    dict(completed(cpu_ns), cpu_accounting=dict(selected_source="process_clock", wait_target_ns=cpu_ns)),
                    dict(completed(cpu_ns), cpu_accounting=dict(selected_source="wait_rusage", wait_target_ns=cpu_ns - 1)),
                    dict(completed(cpu_ns), cpu_time_sampling={}), dict(completed(cpu_ns), cpu_time_normalization={}),
                    dict(completed(cpu_ns), steps=[]), dict(completed(cpu_ns), work_measurement={}), dict(timeout(2_000_001), reason="wall time limit exceeded"),
                    dict(timeout(2_000_001), verdict_source="wall_time"), timeout(2_000_000), timeout(1_500_001), completed(2_000_001)]:
            with self.subTest(result=bad), self.assertRaises(TimingUnavailable):
                _receipt_vote(req, BoundResult(req, bad), Fraction(1), Fraction(1_500_000))
        # Even an equal-valued request from a previous submission cannot be reused.
        for stale in [replace(req), replace(req, slot=2), replace(req, repetition=0), replace(req, raw_limit_ms=1)]:
            with self.subTest(stale=stale), self.assertRaises(TimingUnavailable):
                _receipt_vote(req, BoundResult(stale, completed(1)), Fraction(1), Fraction(1_500_000))
        for bad_limit in (True, False, 0, -1, 0.7, 600_000_000_001):
            with self.subTest(bad_limit=bad_limit), self.assertRaises(ValueError):
                decide(PROFILE, bad_limit, lambda _: self.fail("invalid threshold launched a worker"))
        def broken_transport(request):
            raise TimeoutError("no native receipt")
        with self.assertRaises(TimeoutError):
            decide(PROFILE, 1, broken_transport)
        def error_result(request):
            return BoundResult(request, dict(status="Runtime Error", exit_code=1))
        with self.assertRaises(TimingUnavailable) as failure:
            decide(PROFILE, 1, error_result)
        self.assertEqual(failure.exception.response.result["status"], "Runtime Error")

    def test_exhausts_all_fifteen_observation_truth_tables(self):
        receipts = [timeout(1_000_001), completed(1_000_000)]
        histogram = Counter()
        for bits in product((False, True), repeat=15):
            # Compute an independent exhaustive majority from all fifteen.
            expected = sum(sum(bits[i:i + 3]) >= 2 for i in range(0, 15, 3)) >= 3
            def launch(req):
                return BoundResult(req, receipts[bits[3 * req.slot + req.repetition]])
            decision = decide(PROFILE, 1_000_000, launch)
            self.assertEqual(decision.within_limit, expected, bits)
            histogram[decision.launches] += 1
        self.assertEqual(sum(histogram.values()), 32768)
        self.assertEqual(set(histogram), set(range(6, 16)))

    def test_public_native_worker_responses(self):
        # Replay the original hash-verified request order, worker identities,
        # program/input/body hashes, exact CPU accounting and setup-failure audit.
        subprocess.run([sys.executable, "-B", str(NATIVE / "replay_live.py")], check=True, capture_output=True)
        reg = json.loads((NATIVE / "registration.json").read_bytes())
        cases = {r["case"]: r for r in reg["cases"]}
        counts = Counter()
        for slot in (0, 1):
            for attempt in (NATIVE, NATIVE / "attempt1"):
                path = attempt / "evidence" / f"h{slot}" / "trials.jsonl"
                for row in map(json.loads, path.read_bytes().splitlines()):
                    case = cases[row["case"]]
                    self.assertEqual(row["body_sha256"], case["body_sha256"])
                    raw_ms = case["limit_ms"]
                    req = RunRequest(slot, row["rep"], raw_ms)
                    res = BoundResult(req, row["result"])
                    counts[row["status"]] += 1
                    if attempt != NATIVE:
                        with self.assertRaises(TimingUnavailable):
                            _receipt_vote(req, res, Fraction(1), raw_ms * 1_000_000)
                    else:
                        observed = _receipt_vote(req, res, Fraction(1), raw_ms * 1_000_000)
                        self.assertEqual(observed, row["cpu_ns"] <= raw_ms * 1_000_000)
        self.assertEqual(counts, {"Time Limit Exceeded": 60, "Accepted": 60, "Wrong Answer": 6,
                                  "Container Initialization Failed": 126})


if __name__ == "__main__":
    unittest.main()
