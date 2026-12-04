from collections import deque
import unittest
from urllib.request import Request

from pace import NANOSECONDS_PER_SECOND, REQUESTS_PER_MINUTE, WINDOW_NS, PacedOpener


class FakeClock:
    def __init__(self):
        self.ns = 0

    def now(self):
        return self.ns

    def wait(self, seconds):
        self.ns += max(1, round(seconds * NANOSECONDS_PER_SECOND))


class WorkerBudget:
    """Model the fixed one-minute, 60-request server budget."""

    def __init__(self, clock):
        self.clock = clock
        self.window_start = None
        self.count = 0
        self.charged = []

    def open(self, request):
        if request.full_url.endswith("/internal/worker-instance"):
            return 204
        now = self.clock.now()
        if self.window_start is None or now - self.window_start >= WINDOW_NS:
            self.window_start = now
            self.count = 0
        if self.count == 60:
            return 429
        self.count += 1
        self.charged.append(now)
        return 200


class PacingTest(unittest.TestCase):
    def test_240_cases_and_supplemental_calls_fit_the_worker_rate_limit(self):
        clock = FakeClock()
        server = WorkerBudget(clock)
        opener = PacedOpener(server, now=clock.now, wait=clock.wait)
        target = Request("https://worker.invalid/execute", data=b"{}")
        for _ in range(240 * 3 + 8 + 6):
            self.assertEqual(opener.open(target), 200)
        self.assertEqual(len(server.charged), 734)
        window = deque()
        for stamp in server.charged:
            while window and stamp - window[0] >= WINDOW_NS:
                window.popleft()
            window.append(stamp)
            self.assertLessEqual(len(window), REQUESTS_PER_MINUTE)

    def test_discovery_does_not_consume_slot_budget_or_serialise_other_slots(self):
        clock = FakeClock()
        first, second = WorkerBudget(clock), WorkerBudget(clock)
        a = PacedOpener(first, now=clock.now, wait=clock.wait)
        b = PacedOpener(second, now=clock.now, wait=clock.wait)
        self.assertEqual(a.open(Request("https://worker.invalid/execute")), 200)
        self.assertEqual(a.open(Request("https://worker.invalid/internal/worker-instance")), 204)
        self.assertEqual(b.open(Request("https://other-worker.invalid/compile")), 200)
        self.assertEqual((first.charged, second.charged), ([0], [0]))
        self.assertEqual(clock.now(), 0)


if __name__ == "__main__":
    unittest.main()
