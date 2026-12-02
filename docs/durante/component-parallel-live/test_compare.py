import unittest

import compare


class PairedTest(unittest.TestCase):
    def setUp(self):
        digest = "1" * 64
        self.cases = [f"test-{n}" for n in range(8)]
        self.order = [[name, mode] for name in self.cases for mode in ("serial", "parallel")]
        self.registration = dict(performance_cases=self.cases, paired_order=self.order,
                                 gce_http_sha256=digest, compiler_artifacts_sha256=digest,
                                 tolerance_percent=30)
        self.native = dict(medians={name: dict(cpu_ns=100) for name in self.cases},
                           receipts_sha256={"trials.jsonl": digest}, artifacts_sha256=digest)
        self.rows = [dict(case=name, mode=mode, instances=list("abcde"), status="Accepted",
                          launches=15, restarts=0, elapsed_ns=20 if mode == "serial" else 5,
                          reference_cpu_ns=[70, 1]) for name, mode in self.order]

    def test_same_runtime_reference_for_both_modes(self):
        result = compare.measure(self.registration, self.rows, self.native)
        self.assertEqual(result["median_paired_speedup"], 4)
        self.assertEqual(result["modes"]["serial"]["passing"], 8)
        self.assertEqual(result["modes"]["parallel"]["passing"], 8)
        self.rows[0]["reference_cpu_ns"] = [1301, 10]
        self.assertEqual(compare.measure(self.registration, self.rows, self.native)["modes"]["serial"]["passing"], 7)

    def test_reject_replaced_worker_and_wrong_order(self):
        self.rows[2]["instances"] = list("abcdz")
        with self.assertRaisesRegex(ValueError, "binding"):
            compare.measure(self.registration, self.rows, self.native)
        self.rows[2]["instances"] = list("abcde")
        with self.assertRaisesRegex(ValueError, "order"):
            compare.measure(self.registration, list(reversed(self.rows)), self.native)
