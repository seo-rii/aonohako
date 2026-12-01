from fractions import Fraction
import gzip
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

PYTHON = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PYTHON))
from aonohako.fleet import FleetClock, FleetUnavailable, InstanceChanged, TimingUnavailable
from aonohako.http_fleet import fixed_reference

KEYS = tuple(f"probe-{i:02d}" for i in range(24))
REFERENCE = {k: [100] * 7 for k in KEYS}
MS = 1_000_000


def completed(cpu_ns=MS, status="Accepted", **fields):
    return dict(status=status, verdict_source="stdout", exit_code=0,
                cpu_time_ns=cpu_ns, cpu_accounting=dict(selected_source="wait_rusage", wait_target_ns=cpu_ns),
                **fields)


def timeout(raw_ms):
    cpu = raw_ms * MS + 1
    return dict(status="Time Limit Exceeded", verdict_source="cpu_time",
                reason="cpu time limit exceeded", cpu_time_ns=cpu,
                cpu_accounting=dict(selected_source="wait_rusage", wait_target_ns=cpu))


class WorkerStub:
    def __init__(self, slot):
        self.slot = slot
        self.process = f"original-{slot}"
        self.sample = 100
        self.batches = []
        self.calls = []
        self.result = lambda submission, limit: completed(status=submission["status"])

    def identity(self):
        return self.process

    def probes(self, expected_instance, slot):
        assert slot == self.slot
        if self.process != expected_instance:
            raise InstanceChanged()
        self.batches.append(self.process)
        return {k: [self.sample] * 3 for k in reversed(KEYS)}

    def execute(self, expected_instance, submission, raw_limit_ms):
        if self.process != expected_instance:
            raise InstanceChanged()
        self.calls.append((self.process, raw_limit_ms))
        return self.result(submission, raw_limit_ms)


class FleetTest(unittest.TestCase):
    def setUp(self):
        self.workers = [WorkerStub(i) for i in range(5)]
        self.clock = FleetClock(REFERENCE, self.workers)
        self.target = {"status": "Accepted", "program": "arbitrary-unseen-program"}

    def test_arbitrary_submissions_share_one_price_and_keep_native_checker(self):
        self.workers[0].sample = 120
        decision = self.clock.judge(self.target, 1)
        self.assertEqual((decision.status, decision.launches, decision.restarts), ("Accepted", 6, 0))
        self.assertEqual(decision.scales[0], Fraction(5, 6))
        self.assertEqual(self.workers[0].calls[0], ("original-0", 2))
        other = {"status": "Wrong Answer", "program": "second-independent-program"}
        self.assertEqual(self.clock.judge(other, 4).status, "Wrong Answer")
        self.assertEqual([len(w.batches) for w in self.workers], [1] * 5)

    def test_report_time_uses_third_worker_median_with_censored_samples(self):
        # The worker medians are 5/6, 1, 1.5 ms and two above the limit.
        # A killed launch carries no observation of its completion time.
        self.workers[0].sample = 120
        for worker, samples in zip(self.workers, ([1, None, 1], [1, 1.5, 1], [1, 1.5, 2],
                                                   [None, None], [None, None])):
            values = iter(samples)
            def result(body, raw, values=values):
                value = next(values)
                return timeout(raw) if value is None else completed(int(value * MS), status="Wrong Answer")
            worker.result = result
        decision = self.clock.judge(self.target, 2, report_time=True)
        self.assertEqual((decision.status, decision.reference_cpu_ns, decision.launches),
                         ("Wrong Answer", Fraction(3 * MS, 2), 13))

    def test_time_mode_keeps_fractional_nanoseconds_and_equality(self):
        for worker in self.workers:
            worker.sample = 120
            worker.result = lambda *_: completed(1_000_001)
        value = self.clock.judge(self.target, 1, report_time=True)
        self.assertEqual(value.reference_cpu_ns, Fraction(5_000_005, 6))
        self.assertEqual(value.launches, 15)
        self.assertIsNone(self.clock.judge(self.target, 1).reference_cpu_ns)
        for worker in self.workers:
            worker.result = lambda *_: completed(1_200_000)
        self.assertEqual(self.clock.judge(self.target, 1, report_time=True).reference_cpu_ns, MS)

    def test_rank_two_is_an_explicit_alternative_with_the_same_worker_guards(self):
        for slot, worker in enumerate(self.workers):
            worker.result = (lambda _, raw: timeout(raw)) if slot >= 2 else (
                lambda _, raw, n=slot: completed((n + 1) * MS))
        clock = FleetClock(REFERENCE, self.workers, worker_rank=2)
        outcome = clock.judge(self.target, 2, report_time=True)
        self.assertEqual((outcome.status, outcome.reference_cpu_ns), ("Accepted", 2 * MS))
        self.assertEqual(self.clock.judge(self.target, 2).status, "Time Limit Exceeded")

    def test_time_mode_has_no_duration_for_verified_tle(self):
        # A completed native execution inside its rounded-up raw cutoff can
        # still exceed the common limit. Both it and a native TLE vote over.
        for worker in self.workers:
            worker.sample = 120
            worker.result = lambda *_: completed(1_500_000)
        self.workers[0].result = lambda _, raw: timeout(raw)
        decision = self.clock.judge(self.target, 1, report_time=True)
        self.assertEqual((decision.status, decision.reference_cpu_ns, decision.launches),
                         ("Time Limit Exceeded", None, 6))

    def test_new_epoch_discards_times_already_measured(self):
        last = self.workers[-1]
        def change(instance, body, raw):
            if last.process == "original-4":
                last.process = "replacement"
                for worker in self.workers:
                    worker.result = lambda *_: completed(11)
                raise InstanceChanged()
            return completed(11)
        last.execute = change
        decision = self.clock.judge(self.target, 2, report_time=True)
        self.assertEqual((decision.reference_cpu_ns, decision.restarts, decision.launches), (11, 1, 27))
        self.assertEqual([len(w.batches) for w in self.workers], [1, 1, 1, 1, 2])

    def test_changed_slot_between_submissions_only_recalibrates_that_slot(self):
        self.clock.judge(self.target, 2)
        worker = self.workers[1]
        worker.process, worker.sample = "replacement", 400
        decision = self.clock.judge(self.target, 1)
        self.assertEqual(decision.scales[1], Fraction(1, 4))
        self.assertEqual(decision.instances[1], "replacement")
        self.assertEqual(worker.calls[-1], ("replacement", 4))
        self.assertEqual([len(w.batches) for w in self.workers], [1, 2, 1, 1, 1])

    def test_partial_calibration_is_discarded_after_replacement(self):
        worker = self.workers[1]
        original = worker.probes
        def probes(instance, slot):
            worker.process = "replacement"
            return original(instance, slot)
        worker.probes = probes
        decision = self.clock.judge(self.target, 1)
        self.assertEqual(decision.restarts, 1)
        self.assertEqual(worker.batches, ["replacement"])
        self.assertEqual([len(w.batches) for w in self.workers], [1] * 5)
        self.assertEqual(decision.launches, 6)

    def test_replacement_during_voting_restarts_even_unaffected_votes(self):
        worker = self.workers[2]
        original = worker.execute
        def execute(instance, submission, raw_limit_ms):
            if instance == "original-2":
                worker.process = "replacement"
                for w in self.workers:
                    w.result = lambda body, raw: timeout(raw)
            return original(instance, submission, raw_limit_ms)
        worker.execute = execute
        decision = self.clock.judge(self.target, 1)
        self.assertEqual((decision.status, decision.launches, decision.restarts),
                         ("Time Limit Exceeded", 10, 1))
        self.assertEqual([len(w.batches) for w in self.workers], [1, 1, 2, 1, 1])
        self.assertEqual([len(w.calls) for w in self.workers], [4, 4, 2, 0, 0])

    def test_replacement_in_skipped_slot_is_caught_before_return(self):
        last = self.workers[4]
        self.workers[0].result = lambda *_: (setattr(last, "process", "changed") or completed())
        decision = self.clock.judge(self.target, 2)
        self.assertEqual(decision.restarts, 1)
        self.assertEqual(decision.launches, 12)
        self.assertEqual(last.batches, ["original-4", "changed"])

    def test_unstable_fleet_has_bounded_retries_and_returns_no_tle(self):
        worker = self.workers[0]
        def churn(*_):
            worker.process += "X"
            raise InstanceChanged()
        worker.execute = churn
        with self.assertRaisesRegex(FleetUnavailable, "kept changing"):
            self.clock.judge(self.target, 5)
        self.assertEqual(len(worker.batches), 3)

    def test_duplicate_slots_and_invalid_probe_batches_do_not_admit(self):
        self.workers[-1].process = self.workers[0].process
        with self.assertRaisesRegex(FleetUnavailable, "distinct"):
            self.clock.judge(self.target, 2)
        self.assertFalse(any(w.batches for w in self.workers))
        self.workers[-1].process = "replaced"
        original = self.workers[2].probes
        for bad in ({}, {k: [2, True, 2] for k in KEYS}, {k: [0, 2, 2] for k in KEYS}):
            self.workers[2].probes = Mock(return_value=bad)
            with self.subTest(bad=next(iter(bad.values()), None)), self.assertRaises(ValueError):
                self.clock.judge(self.target, 4)
        self.workers[2].probes = original
        self.assertEqual(self.clock.judge(self.target, 4).launches, 6)
        self.assertEqual([len(w.batches) for w in self.workers], [1] * 5)

    def test_native_failures_propagate_the_original_receipt(self):
        for status in ("Memory Limit Exceeded", "Runtime Error", "Container Initialization Failed", "Time Limit Exceeded"):
            native = {"status": status, "reason": "native failure", "verdict_source": "wall_time"}
            self.workers[0].result = lambda *_: native
            with self.subTest(status=status), self.assertRaises(TimingUnavailable) as err:
                self.clock.judge(self.target, 8)
            self.assertIs(err.exception.response.result, native)

    def test_inconsistent_completed_checks_never_turn_into_votes(self):
        self.workers[1].result = lambda *_: completed(status="Wrong Answer", stdout="other")
        with self.assertRaisesRegex(TimingUnavailable, "inconsistent"):
            self.clock.judge(self.target, 8)

    def test_reported_times_reproduce_both_archived_first_five_cohorts(self):
        # The study journals contain uncensored wait4 samples. Wrap them as
        # native receipts so the SDK can be compared to the published times.
        root = PYTHON.parent / "docs/durante"
        reference = fixed_reference()
        for folder in ("cloud-run-global-probes", "cloud-run-probe-fleets"):
            study = root / folder
            expected = json.loads((study / "results.json").read_bytes())
            if folder == "cloud-run-probe-fleets":
                expected = expected["persistent"]
            cases = expected["policies"]["first5"]["cases"]
            workers = []
            for slot in range(5):
                samples = {}
                with gzip.open(study / f"evidence/h{slot}/trials.jsonl.gz", "rt") as f:
                    for row in map(json.loads, f):
                        values = samples.setdefault(row["case"], [None] * 3)
                        self.assertIsNone(values[row["rep"]])
                        values[row["rep"]] = row["cpu_ns"]
                probes = {k: samples[k] for k in reference}
                pending = {k: iter(samples[k]) for k in cases}
                def execute(instance, case, raw_ms, pending=pending):
                    cpu = next(pending[case])
                    self.assertLessEqual(cpu, raw_ms * MS)
                    return completed(cpu)
                workers.append(Mock(identity=Mock(return_value=str(slot)),
                                    probes=Mock(return_value=probes), execute=execute))
            clock = FleetClock(reference, workers)
            for case, row in cases.items():
                with self.subTest(study=folder, case=case):
                    verdict = clock.judge(case, 60_000, report_time=True)
                    self.assertEqual(verdict.reference_cpu_ns, Fraction(*row["exact_ns"]))
                    self.assertEqual((verdict.status, verdict.launches), ("Accepted", 15))

    def test_archived_live_trials_match_all_21_decisions_through_sdk(self):
        docs = PYTHON.parent / "docs/durante"
        baseline = docs / "cloud-run-global-probes"
        study = docs / "cloud-run-live-quorum"
        def journal(path):
            with gzip.open(path, "rt") as data:
                return [json.loads(line) for line in data]
        keys = json.loads((baseline / "registration.json").read_text())["control_keys"]
        reference = {key: [] for key in keys}
        for row in journal(baseline / "evidence/gce/trials.jsonl.gz"):
            if row["case"] in reference:
                reference[row["case"]].append(row["cpu_ns"])
        workers, pending = [], []
        for i in range(5):
            evidence = study / f"evidence/h{i}"
            identity = json.loads((evidence / "identity.json").read_text())["instance_uuid"]
            batch = {key: [] for key in keys}
            for row in journal(evidence / "probes.jsonl.gz"):
                batch[row["case"]].append(row["cpu_ns"])
            rows = iter(journal(evidence / "decisions.jsonl.gz"))
            pending.append(rows)
            def run(instance, case, raw_ms, rows=rows, identity=identity):
                row = next(rows)
                self.assertEqual((row["case"], row["raw_limit_ms"], row["response"]["instance_uuid"]),
                                 (case, raw_ms, instance))
                self.assertEqual(instance, identity)
                return row["response"]["result"]
            workers.append(Mock(identity=Mock(return_value=identity), probes=Mock(return_value=batch), execute=run))
        clock = FleetClock(reference, workers)
        expected = json.loads((study / "results.json").read_text())
        for row in expected["decisions"]:
            result = clock.judge(row["case"], row["limit_ms"])
            self.assertEqual((result.status, result.within_limit, result.launches, result.restarts),
                             (row["status"], row["within_limit"], row["launches"], 0))
        self.assertTrue(all(next(it, None) is None for it in pending))
        self.assertTrue(all(w.probes.call_count == 1 for w in workers))


if __name__ == "__main__":
    unittest.main()
