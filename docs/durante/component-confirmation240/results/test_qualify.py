import unittest

from qualify import TARGETS, combined_report, registered_cases


class QualificationTests(unittest.TestCase):
    def setUp(self):
        self.timing = [{"case_id": "timing", "request_sha256": "a" * 64, "language": "CPP20"}]
        self.measured = [dict(self.timing[0], gce_samples_ns=[1_000_000] * 7,
                              startup_valid=True, startup_ns=1_000_000,
                              ordinary_valid=True, ordinary_ns=1_000_000)]
        self.verdicts = [{"case_id": "negative", "request_sha256": "b" * 64, "language": "CPP20",
                          "expected_status": "Runtime Error"}]
        self.statuses = [dict(self.verdicts[0], target=target, status="Runtime Error") for target in TARGETS]

    def report(self, statuses):
        return combined_report(self.timing, self.measured, self.verdicts, statuses)

    def test_all_six_targets_are_required(self):
        for target in TARGETS:
            with self.subTest(target=target):
                report = self.report([row for row in self.statuses if row["target"] != target])
                self.assertEqual(report["negative_verdicts"], {"passed": 5, "total": 6})
                self.assertEqual(report["qualifies"], {"startup": False, "ordinary": False})
        report = self.report(self.statuses)
        self.assertEqual(report["qualifies"], {"startup": True, "ordinary": True})

    def test_gce_only_and_wrong_cloud_verdicts_do_not_qualify(self):
        self.assertEqual(self.report(self.statuses[-1:])["negative_verdicts"], {"passed": 1, "total": 6})
        for changes in ({"request_sha256": "c" * 64}, {"status": "Memory Limit Exceeded"}, {"transport_error": True}):
            with self.subTest(changes=changes):
                report = self.report([dict(self.statuses[0], **changes), *self.statuses[1:]])
                self.assertEqual(report["qualifies"], {"startup": False, "ordinary": False})

    def test_sealed_manifests_have_240_timing_cases_and_eight_verdicts(self):
        timing, verdicts = registered_cases()
        self.assertEqual(len(timing), 240)
        self.assertEqual(len(verdicts) * len(TARGETS), 48)


if __name__ == "__main__":
    unittest.main()
