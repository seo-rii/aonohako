from datetime import datetime, timezone
from email.message import Message
from io import BytesIO
import unittest
from urllib.error import HTTPError
from urllib.request import Request

from pace import PacedOpener, rate_limit_receipt, retry_after_ns
from recovery import MAX_WAIT_NS, SECOND, candidates, retry
from test_pace import FakeClock


def primary(**changes):
    return dict(dict(phase="case-1", slot=0, request_sha256="digest", ordinal=5, path="/execute",
                     http_status=429, rate_limit_received_ns=0, retry_after_ns=2 * SECOND), **changes)


def error_response(header="2", body=b'{"error":"principal_rate_limited","message":"discard arbitrary body"}'):
    headers = Message()
    headers["Retry-After"] = header
    return HTTPError("https://worker.invalid/execute", 429, "Too Many Requests", headers, BytesIO(body))


class RetryAfterTest(unittest.TestCase):
    def test_delta_seconds_and_absolute_http_date(self):
        start = int(datetime(2026, 12, 4, 1, 0, 0, tzinfo=timezone.utc).timestamp()) * SECOND
        self.assertEqual(retry_after_ns(" 3 ", start), 3 * SECOND)
        self.assertEqual(retry_after_ns("Fri, 04 Dec 2026 01:00:02 GMT", start), 2 * SECOND)
        self.assertEqual(retry_after_ns("Fri, 04 Dec 2026 00:59:59 GMT", start), 0)
        for bad in (None, "-1", "2.3", "not a date", "１", "9" * 81):
            self.assertIsNone(retry_after_ns(bad, start))

    def test_release_safe_rate_limit_metadata(self):
        detail = rate_limit_receipt(error_response())
        self.assertEqual(detail["retry_after_ns"], 2 * SECOND)
        self.assertEqual(detail["rate_limit_error_code"], "principal_rate_limited")
        self.assertNotIn("response_body", detail)
        self.assertTrue(rate_limit_receipt(error_response(body=b"x" * 4097))["rate_limit_response_truncated"])

    def test_primary_pacer_does_not_resend_429(self):
        calls = []
        starts = []

        class FailsOnce:
            def open(self, request, **kwargs):
                calls.append(request.full_url)
                raise error_response()

        clock = FakeClock()
        pacer = PacedOpener(FailsOnce(), now=clock.now, wait=clock.wait)
        with self.assertRaises(HTTPError):
            pacer.open(Request("https://worker.invalid/execute"), on_start=starts.append)
        self.assertEqual(starts, [0])
        self.assertEqual(len(calls), 1)

    def test_pacing_cannot_start_a_request_after_retry_deadline(self):
        calls = []

        class Stub:
            def open(self, request, **kwargs):
                calls.append(kwargs["timeout"])
                return 200

        clock = FakeClock()
        pacer = PacedOpener(Stub(), now=clock.now, wait=clock.wait)
        req = Request("https://worker.invalid/execute")
        self.assertEqual(pacer.open(req, deadline_ns=SECOND, timeout=15), 200)
        with self.assertRaises(TimeoutError):
            pacer.open(req, deadline_ns=SECOND, timeout=15)
        self.assertEqual(calls, [1])


class RecoveryTest(unittest.TestCase):
    def test_attempts_reference_primary_and_honor_retry_after(self):
        original = primary()
        clock = FakeClock()
        issued, rows = [], []

        def run(attempt):
            issued.append(clock.now())
            status = 429 if attempt == 1 else 200
            return dict(case_id=original["phase"], slot=original["slot"], request_sha256="digest",
                        wire_attempt=True, http_status=status, rate_limit_received_ns=clock.now(),
                        retry_after_ns=3 * SECOND if status == 429 else None)

        retry(original, run_one=run, write=rows.append, deadline=20 * SECOND, now=clock.now, wait=clock.wait)
        self.assertEqual(issued, [2 * SECOND, 5 * SECOND])
        self.assertEqual([r["primary_ordinal"] for r in rows], [5, 5])
        self.assertEqual([r["http_status"] for r in rows], [429, 200])
        self.assertEqual(original["http_status"], 429)

    def test_elapsed_headers_and_budgeted_skips(self):
        clock = FakeClock()
        clock.ns = 5 * SECOND
        rows = []
        calls = []

        def run(attempt):
            calls.append(clock.now())
            return dict(case_id="case-1", slot=0, request_sha256="digest", wire_attempt=True, http_status=200)

        retry(primary(), run_one=run, write=rows.append, deadline=10 * SECOND, now=clock.now, wait=clock.wait)
        self.assertEqual(calls, [5 * SECOND])
        for changes, expected in [
            (dict(retry_after_ns=clock.ns + MAX_WAIT_NS + 1), "retry_after_exceeds_wait_budget"),
            (dict(retry_after_ns=10 * SECOND), "retry_deadline"),
        ]:
            rows = []
            retry(primary(**changes), run_one=run, write=rows.append, deadline=10 * SECOND,
                  now=clock.now, wait=clock.wait)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["skipped"], expected)
            self.assertFalse(rows[0]["wire_attempt"])
        self.assertEqual(calls, [5 * SECOND])

    def test_selects_real_429_and_prioritizes_ordinary_slot(self):
        rows = [primary(slot=2, ordinal=1), primary(path="/compile", ordinal=2),
                primary(http_status=200, ordinal=3), primary(ordinal=4), primary(ordinal=8)]
        self.assertEqual([(r["slot"],r["ordinal"]) for r in candidates(rows)], [(0,4),(2,1)])


if __name__ == "__main__":
    unittest.main()
