from collections import deque
from itertools import product
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from aonohako.fleet import FleetUnavailable, InstanceChanged, TimingUnavailable
from aonohako.milan import PROFILE, SCALE, judge_milan


def native(ns, status="Accepted"):
    result = dict(cpu_time_ns=ns, cpu_accounting=dict(selected_source="wait_rusage", wait_target_ns=ns),
                  status=status, exit_code=0, verdict_source="stdout")
    if status == "Time Limit Exceeded":
        result.update(verdict_source="cpu_time", reason="cpu time limit exceeded")
    return result


class Worker:
    def __init__(self, samples=(), *, profile=PROFILE, epoch="A"):
        self.samples = deque(samples)
        self.identity = (epoch, profile)
        self.requests = []

    def clock_identity(self):
        return self.identity

    def execute(self, epoch, payload, raw_limit):
        self.requests.append((epoch, payload, raw_limit))
        sample = self.samples.popleft()
        if callable(sample):
            return sample(self)
        return sample


class MilanTests(unittest.TestCase):
    def test_first_matching_model_and_three_native_receipts(self):
        earlier = Worker(profile=None)
        worker = Worker([native(n, "Wrong Answer") for n in [67, 51, 83]])
        untouched = Worker()
        result = judge_milan([earlier, worker, untouched], {"program": "p"}, 80)
        self.assertEqual((result.status, result.reference_cpu_ns, result.launches, result.instances),
                         ("Wrong Answer", SCALE * 67, 3, ("A",)))
        self.assertEqual(worker.requests, [("A", {"program": "p"}, 114)] * 3)
        self.assertFalse(earlier.requests or untouched.requests)

    def test_suppressed_display_logs_still_allow_internal_output_comparison(self):
        body = {"emit_logs": False}
        worker = Worker([native(1), native(1), native(1) | {"stdout": "different"}])
        with self.assertRaises(TimingUnavailable):
            judge_milan([worker], body, 1)
        self.assertEqual(body, {"emit_logs": False})
        self.assertTrue(all(payload["emit_logs"] for _, payload, _ in worker.requests))

    def test_every_censoring_order_matches_the_full_three_run_median(self):
        # With a 1 ms common limit the upward-rounded native limit is 2 ms.
        # 1.5 ms completes normally but exceeds the common limit.
        for times in product([1_000_000, 1_500_000, 2_000_001], repeat=3):
            runs = [native(n, "Time Limit Exceeded" if n > 2_000_000 else "Accepted") for n in times]
            with self.subTest(times=times):
                verdict = judge_milan([Worker(runs)], {}, 1)
                price = SCALE * sorted(times)[1]
                self.assertEqual(verdict.within_limit, price <= 1_000_000)
                self.assertEqual(verdict.reference_cpu_ns, price if price <= 1_000_000 else None)

    def test_profile_loss_discards_earlier_receipts(self):
        def lose_profile(worker):
            worker.identity = ("A", None)
            return native(20)
        old = Worker([native(10), lose_profile])
        new = Worker([native(31), native(33), native(32)], epoch="B")
        result = judge_milan([old, new], {}, 4)
        self.assertEqual((result.reference_cpu_ns, result.instances, result.restarts, result.launches),
                         (SCALE * 32, ("B",), 1, 5))

    def test_absent_profile_and_repeated_replacement_fail_closed(self):
        worker = Worker(profile="some-future-profile")
        with self.assertRaises(FleetUnavailable):
            judge_milan([worker], {}, 1)
        self.assertFalse(worker.requests)
        def replaced(_):
            raise InstanceChanged("stale native request")
        with self.assertRaises(FleetUnavailable):
            judge_milan([Worker([replaced, replaced])], {}, 1, max_restarts=1)

    def test_native_auditing_and_verdict_preservation(self):
        for last in (native(1, "Wrong Answer"), native(1) | {"stdout_truncated": True},
                     native(1) | {"work_measurement": {}}, native(100, "Time Limit Exceeded")):
            with self.subTest(last=last), self.assertRaises(TimingUnavailable):
                judge_milan([Worker([native(1), native(1), last])], {}, 1)
        with self.assertRaises(ValueError):
            judge_milan([Worker()], {}, 600_000)


if __name__ == "__main__":
    unittest.main()
