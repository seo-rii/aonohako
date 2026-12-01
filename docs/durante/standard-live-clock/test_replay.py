"""Regression checks for matching product artifacts, native receipts and signed errors."""

from fractions import Fraction
import json
import unittest
from unittest.mock import patch

import replay


class ProductStudy(unittest.TestCase):
    def test_complete_replay_matches_committed_results(self):
        result = replay.evaluate()
        self.assertEqual(result, replay.read(replay.HERE / "results.json"))
        self.assertEqual(result["original"]["actual_http"], 110)
        self.assertEqual(result["compile_once"]["actual_http"], 143)
        decisions = result["compile_once"]["sdk"]
        self.assertEqual([d["launches"] for d in decisions], [15, 15, 15, 8])
        self.assertIsNone(decisions[-1]["reference_cpu_ns"])

    def test_sdk_request_must_match_the_artifact_and_common_cutoff(self):
        read = replay.read

        def tampered(path):
            value = read(path)
            if path.name == "decisions.json" and path.parent.name == "cloud-shared":
                value[0]["body_sha256"] = value[1]["body_sha256"]
            return value

        with patch.object(replay, "read", side_effect=tampered):
            with self.assertRaisesRegex(ValueError, "SDK common request differs"):
                replay.evaluate()

    def test_inclusive_limits_and_request_matching(self):
        reference = {(mode, "test"): ("hash", 1000) for mode in ("ordinary", "standard")}
        for ns, within in [(699, False), (700, True), (1300, True), (1301, False)]:
            with self.subTest(ns=ns):
                scores = replay.compare(Fraction(ns), ["hash"], "test", reference)
                self.assertEqual(scores["ordinary"]["within_30"], within)
                self.assertEqual(scores["standard"]["signed_error"], float(Fraction(ns, 1000) - 1))
        for hashes in ([], ["different"], ["hash", "different"]):
            compared = replay.compare(Fraction(1000), hashes, "test", reference)
            self.assertIn("unavailable", compared["ordinary"])
            self.assertNotIn("signed_error", compared["standard"])

    def test_stderr_stream_and_terminal_result(self):
        lines = [
            ("log", {"stream": "stderr", "chunk": "hello "}),
            ("log", {"stream": "stderr", "chunk": "judge\n"}),
            ("result", {"status": "Accepted", "stdout": "42\n"}),
        ]
        raw = "".join(f"event: {kind}\r\ndata: {json.dumps(data)}\r\n\r\n" for kind, data in lines)
        self.assertEqual(replay.terminal(raw)["stderr"], "hello judge\n")
        with self.assertRaisesRegex(ValueError, "data after"):
            replay.terminal(raw + raw)

    def test_wall_timeout_cannot_prove_cpu_limit(self):
        timeout = {
            "status": "Time Limit Exceeded",
            "verdict_source": "wall_time",
            "reason": "wall time limit exceeded",
        }
        with self.assertRaisesRegex(ValueError, "ambiguous timeout"):
            replay.native(timeout, "", "Time Limit Exceeded")

    def test_forged_canonical_or_wire_digest(self):
        body = {"b": 1, "a": 2}
        claims = {
            "canonical_request_sha256": replay.packet.fingerprint(body),
            "request_sha256": replay.digest(b'{"b":1,"a":2}'),
        }
        self.assertEqual(replay.request_match(claims, body), replay.packet.fingerprint(body))
        for key in claims:
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "different HTTP request"):
                replay.request_match({**claims, key: "0" * 64}, body)


if __name__ == "__main__":
    unittest.main()
