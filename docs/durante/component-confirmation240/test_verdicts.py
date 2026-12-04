from hashlib import sha256
import unittest

from score import combined_report
from verdicts import verdict_report


def registration(name, expected):
    return dict(case_id=name, language="CPP20", expected_status=expected,
                request_sha256=sha256(name.encode()).hexdigest())


def observation(case, **details):
    return dict(case_id=case["case_id"], request_sha256=case["request_sha256"], **details)


class NegativeVerdictTest(unittest.TestCase):
    def test_both_statuses_must_match_exactly(self):
        cases = [registration("error-a", "Runtime Error"), registration("error-b", "Runtime Error"),
                 registration("memory-a", "Memory Limit Exceeded"), registration("memory-b", "Memory Limit Exceeded")]
        rows = [observation(case, status=case["expected_status"]) for case in cases]
        report = verdict_report(cases, rows)
        self.assertTrue(report["qualifies"])
        self.assertEqual(report["total"], dict(enrolled=4, passed=4))
        self.assertEqual(report["by_expected_status"]["Memory Limit Exceeded"], dict(enrolled=2, passed=2))
        rows[0]["status"] = "runtime error"
        rows[2]["status"] = "Runtime Error"
        report = verdict_report(cases, rows)
        self.assertFalse(report["qualifies"])
        self.assertEqual(report["total"]["wrong_status"], 2)

    def test_absent_and_transport_failures_are_not_runtime_errors(self):
        expected = [registration(f"error-{i}", "Runtime Error") for i in range(4)]
        rows = [observation(expected[0], status="Runtime Error", transport_error=True),
                observation(expected[1], status="Unavailable"), observation(expected[2], status="Runtime Error")]
        rows[2]["request_sha256"] = "0" * 64
        report = verdict_report(expected, rows)
        self.assertEqual(report["total"], dict(enrolled=4, passed=0,
                                              transport_unavailable=2, missing=1, request_mismatch=1))
        self.assertTrue(all(row["status"] is None for row in report["cases"].values()))

    def test_verdict_gate_is_independent_of_cpu_denominator(self):
        cpu_case = registration("cpu-case", "Runtime Error")
        good = observation(cpu_case, gce_samples_ns=[1_000_000] * 7,
                           startup_ns=1_000_000, startup_valid=True,
                           ordinary_ns=12_000_000, ordinary_valid=True)
        neg_case = registration("bad-output", "Runtime Error")
        neg_run = observation(neg_case, status="Runtime Error")
        passing = combined_report([cpu_case], [good], [neg_case], [neg_run])
        self.assertEqual(passing["qualifies"], dict(startup=True, ordinary=False))
        missing = combined_report([cpu_case], [good], [neg_case], [])
        self.assertEqual(missing["qualifies"], dict(startup=False, ordinary=False))
        self.assertEqual(passing["accuracy"], missing["accuracy"])
        self.assertEqual(missing["accuracy"]["summaries"]["all"]["startup"]["enrolled"], 1)
        self.assertEqual(missing["negative_verdicts"]["total"]["enrolled"], 1)
        with self.assertRaises(ValueError):
            combined_report([cpu_case], [good], [cpu_case], [])

    def test_duplicates_and_extra_receipts_are_rejected(self):
        case = registration("error-a", "Runtime Error")
        other = registration("error-b", "Runtime Error")
        result = observation(case, status="Runtime Error")
        with self.assertRaises(ValueError):
            verdict_report([case, case], [])
        duplicate_wire = dict(other, request_sha256=case["request_sha256"])
        with self.assertRaises(ValueError):
            verdict_report([case, duplicate_wire], [])
        with self.assertRaises(ValueError):
            verdict_report([case], [result, result])
        with self.assertRaises(ValueError):
            verdict_report([case], [observation(other, status="Runtime Error")])


if __name__ == "__main__":
    unittest.main()
