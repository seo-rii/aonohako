import gzip
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
import json
from pathlib import Path
import sys
from threading import Thread
import unittest

PYTHON = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PYTHON))
from aonohako.http_fleet import (HTTPWorker, INSTANCE, REFERENCE_RECEIPT, InstanceChanged,
                                 ProtocolError, _request_limit, _terminal, fixed_reference)


class WireTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.old, cls.new = "a" * 32, "b" * 32

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def reply(self, status, raw, kind):
                self.send_response(status)
                self.send_header(INSTANCE, self.server.epoch)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self):
                self.server.auth = self.headers.get("Authorization")
                self.reply(204, b"", "text/plain")

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if self.headers.get(INSTANCE) != self.server.epoch:
                    return self.reply(412, b'{"error":"worker_instance_changed"}', "application/json")
                self.server.last = body
                if self.path == "/execute":
                    return self.reply(200, b': heartbeat\r\n\r\nevent: progress\r\ndata: {}\r\n\r\n'
                                           b'event: result\r\ndata: {"status":"Accepted","stdout":"321"}\r\n\r\n',
                                      "text/event-stream")
                data = dict(reference_sha256=self.server.receipt, probes={"x":[3, 4, 5]})
                self.reply(200, json.dumps(data).encode(), "application/json")

        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.thread = Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.client = HTTPWorker(f"http://127.0.0.1:{cls.server.server_port}",
                                lambda: {"Authorization":"Bearer local-test"})

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.thread.join()
        cls.server.server_close()

    def setUp(self):
        self.server.epoch = self.old
        self.server.receipt = REFERENCE_RECEIPT
        self.server.last = None

    def test_guards_real_http_and_preserves_independent_watchdog(self):
        self.assertEqual(self.client.identity(), self.old)
        self.assertEqual(self.server.auth, "Bearer local-test")
        self.assertEqual(self.client.probes(self.old, 3), {"x":[3,4,5]})
        self.assertEqual(self.server.last, {"slot":3})
        req = {"lang":"PYTHON3","stdin":"abc","limits":{"time_ms":2,"wall_time_ms":5000,"memory_mb":256}}
        result = self.client.execute(self.old, req, 4)
        self.assertEqual(result, {"status":"Accepted", "stdout":"321"})
        self.assertEqual(self.server.last["limits"], {"time_ms":4,"wall_time_ms":5000,"memory_mb":256})
        self.assertEqual(req["limits"]["time_ms"], 2)
        self.assertEqual(self.server.last["stdin"], "abc")

    def test_changed_worker_does_not_return_a_native_receipt(self):
        self.server.epoch = self.new
        with self.assertRaises(InstanceChanged):
            self.client.execute(self.old, {"limits":{"time_ms":1}}, 2)
        self.assertIsNone(self.server.last)
        self.assertEqual(self.client.identity(), self.new)

    def test_truncated_malformed_or_nonterminal_stream_is_not_a_verdict(self):
        result = b'event: result\ndata: {"status":"Accepted"}\n'
        for raw in (result, b': heartbeat\n\n', result+b'\n'+result+b'\n',
                    result+b'\nevent: log\ndata: {}\n\n', b'event: result\ndata: null\n\n'):
            with self.subTest(raw=raw), self.assertRaises(ProtocolError):
                _terminal(BytesIO(raw))

    def test_different_reference_and_unpinned_inputs_are_rejected(self):
        self.server.receipt = self.new
        with self.assertRaises(ProtocolError):
            self.client.probes(self.old, 0)
        with self.assertRaises(ValueError):
            _request_limit({"stdin_url":"https://example.org/input","limits":{"time_ms":1}})
        with self.assertRaises(ValueError):
            HTTPWorker("https://user:pass@example.org", lambda: {})

    def test_installed_reference_matches_all_168_original_pinned_runs(self):
        study = PYTHON.parent / "docs/durante/cloud-run-global-probes"
        keys = json.loads((study / "registration.json").read_bytes())["control_keys"]
        samples = {k: [None]*7 for k in keys}
        with gzip.open(study / "evidence/gce/trials.jsonl.gz", "rt") as raw:
            for line in raw:
                row = json.loads(line)
                if row["case"] in samples:
                    samples[row["case"]][row["rep"]] = row["cpu_ns"]
        self.assertEqual(fixed_reference(), samples)
