"""Check the fixed probe/worker API and the serialized body sent by the sealed worker transport."""
from email.message import Message
from hashlib import sha256
import io
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from guest import Panel, load_module


HERE = Path(__file__).resolve().parent
LIVE = load_module("test_sealed_worker_transport", HERE.parent / "cloud-run-native-cutoffs/guest.py")


class WorkerResponse(io.BytesIO):
    headers = Message()
    headers["Content-Type"] = "text/event-stream"


class GuestTests(unittest.TestCase):
    def setUp(self):
        self.panel = Panel.__new__(Panel)
        self.panel.controls = {"beam-rank-short"}
        self.panel.targets = {"example-2000"}
        self.panel.identity = {"panel_sha256": "combined", "instance_uuid": "shared"}
        self.panel.live_guest = LIVE
        self.sealed = dict(language="CPP20", artifact="bin/example", problem="example",
                           stdin="seed\n", expected_stdout="43\n", limit_ms=2000,
                           program_sha256="program", input_sha256="input")
        original = LIVE.body_for(self.sealed, b"registered program")
        self.sealed["body_sha256"] = sha256(original).hexdigest()
        judge = LIVE.LiveJudge.__new__(LIVE.LiveJudge)
        judge.url = "http://127.0.0.1:8092"
        judge.cases = {"example-2000": self.sealed}
        judge.files = {"bin/example": b"registered program"}
        judge.worker = SimpleNamespace(poll=lambda: None)
        judge.identity = {"panel_sha256": "live"}
        judge.ordinal = 0
        self.panel.live = judge
        self.probe = dict(panel_sha256="probes", cpu_ns=123, stdout_sha256="golden probe")
        self.panel.probes = SimpleNamespace(run=lambda case, rep: self.probe | {"case": case, "rep": rep})

    def test_accepts_only_enrolled_names_and_exact_integer_limits(self):
        for request in (dict(case="beam-rank-short", rep=2), dict(case="example-2000", rep=0, raw_limit_ms=600000)):
            self.panel.validate(request)
        bad = [
            {"case": "example-2000", "rep": 0},
            {"case": "beam-rank-short", "rep": 0, "raw_limit_ms": 1},
            {"case": "example-2000", "rep": True, "raw_limit_ms": 1},
            {"case": "example-2000", "rep": 0, "raw_limit_ms": False},
            {"case": "example-2000", "rep": 0, "raw_limit_ms": 0},
            {"case": "example-2000", "rep": 0, "raw_limit_ms": 600001},
            {"case": "example-2000", "rep": 0, "raw_limit_ms": 2, "stdin": "alternate input"},
        ]
        for request in bad:
            with self.subTest(request=request), self.assertRaises(ValueError):
                self.panel.validate(request)

    def test_probe_returns_original_measurement_and_common_identity(self):
        result = self.panel.run({"case": "beam-rank-short", "rep": 8})
        self.assertEqual(result, self.probe | {"case": "beam-rank-short", "rep": 8} | self.panel.identity)

    def test_original_transport_sees_only_cpu_limit_change_and_preserves_result(self):
        calls = []
        verdict = {"status": "WA", "reason": "OUTPUT_MISMATCH", "cpu_time_ns": 123}
        raw = b'event: log\ndata: {"stream":"stdout","chunk":"42\\n"}\n\n'
        raw += b"event: result\ndata: " + json.dumps(verdict).encode() + b"\n\n"

        def open_worker(request, timeout):
            self.assertEqual(request.full_url, "http://127.0.0.1:8092/execute")
            calls.append(request.data)
            return WorkerResponse(raw)

        with patch.object(LIVE.urllib.request, "urlopen", side_effect=open_worker):
            for index, limit in enumerate((1, 600000, 2000), 1):
                result = self.panel.run(dict(case="example-2000", rep=index, raw_limit_ms=limit))
                enrolled = json.loads(LIVE.body_for(self.sealed, b"registered program"))
                enrolled["limits"]["time_ms"] = limit
                self.assertEqual(json.loads(calls[-1]), enrolled)
                self.assertEqual(result["body_sha256"], sha256(calls[-1]).hexdigest())
                self.assertEqual(result["registered_body_sha256"], self.sealed["body_sha256"])
                self.assertEqual(result["result"], verdict)
                self.assertEqual((result["ordinal"], result["stdout"], result["raw_limit_ms"]), (index, "42\n", limit))
                self.assertEqual(result["panel_sha256"], "combined")
                self.assertEqual(self.sealed["limit_ms"], 2000)
        self.assertEqual(sha256(calls[-1]).hexdigest(), self.sealed["body_sha256"])


if __name__ == "__main__":
    unittest.main()
