import gzip
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from contextlib import redirect_stdout
from fractions import Fraction
from io import BytesIO, StringIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Barrier, Lock, Thread
from time import sleep
import unittest
from unittest.mock import Mock, patch

PYTHON = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PYTHON))
from aonohako.http_fleet import (CLOCK_PROFILE, HTTPWorker, INSTANCE, REFERENCE_RECEIPT, STANDARD_REFERENCE_RECEIPT, InstanceChanged,
                                 ProtocolError, _request_limit, _terminal, fixed_reference, main)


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
                for profile in getattr(self.server, "clock_profiles", []):
                    self.send_header(CLOCK_PROFILE, profile)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self):
                if hook := getattr(self.server, "on_discover", None):
                    hook()
                self.server.auth = self.headers.get("Authorization")
                self.reply(204, b"", "text/plain")

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if self.headers.get(INSTANCE) != self.server.epoch:
                    return self.reply(412, b'{"error":"worker_instance_changed"}', "application/json")
                self.server.last = body
                if self.path == "/execute":
                    if hook := getattr(self.server, "before_execute", None):
                        hook()
                        if self.headers.get(INSTANCE) != self.server.epoch:
                            return self.reply(412, b'{"error":"worker_instance_changed"}', "application/json")
                    if hasattr(self.server, "execute_receipt"):
                        self.server.runs.append(body)
                        event = b'event: log\ndata: {"stream":"stdout","chunk":"321"}\n\n'
                        event += b'event: result\ndata: ' + json.dumps(self.server.execute_receipt).encode() + b'\n\n'
                        return self.reply(200, event, "text/event-stream")
                    return self.reply(200, b': heartbeat\r\n\r\nevent: progress\r\ndata: {}\r\n\r\n'
                                           b'event: result\r\ndata: {"status":"Accepted","stdout":"321"}\r\n\r\n',
                                      "text/event-stream")
                data = dict(reference_sha256=self.server.receipt, probes={"x":[3, 4, 5]})
                data.update(self.server.attestation)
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
        self.server.attestation = {}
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

    def test_execute_pacing_reuses_a_budget_without_delaying_other_workers(self):
        now = [-3_000_000_000]
        authenticated_at = []

        def headers():
            authenticated_at.append(now[0])
            return {}

        workers = [
            HTTPWorker(self.client.origin, headers, max_execute_requests_per_minute=54)
            for _ in range(2)
        ]

        def advance(seconds):
            now[0] += round(seconds * 1_000_000_000)

        body = {"limits": {"time_ms": 4}}
        with patch("aonohako.http_fleet.monotonic_ns", side_effect=lambda: now[0]), \
                patch("aonohako.http_fleet.sleep", side_effect=advance) as wait:
            self.assertEqual(workers[0].execute(self.old, body, 4)["status"], "Accepted")
            self.assertEqual(workers[0].identity(), self.old)
            self.assertEqual(workers[1].execute(self.old, body, 4)["status"], "Accepted")
            wait.assert_not_called()
            self.assertEqual(workers[0].execute(self.old, body, 4)["status"], "Accepted")
            wait.assert_called_once_with(1.111111112)
            self.assertEqual(authenticated_at, [-3_000_000_000] * 3 + [-1_888_888_888])

    def test_execute_pacing_rejects_invalid_rate(self):
        for value in (0, -1, 54.0, True):
            with self.subTest(value=value), self.assertRaises(ValueError):
                HTTPWorker(self.client.origin, lambda: {}, max_execute_requests_per_minute=value)

    def test_paced_execute_preserves_the_first_http_429(self):
        calls = []

        def rate_limited(handler):
            calls.append(handler.rfile.read(int(handler.headers["Content-Length"])))
            handler.reply(429, b'{"error":"principal_rate_limited"}', "application/json")

        worker = HTTPWorker(self.client.origin, lambda: {}, max_execute_requests_per_minute=54)
        with patch.object(self.server.RequestHandlerClass, "do_POST", rate_limited), \
                self.assertRaisesRegex(ProtocolError, "HTTP 429"):
            worker.execute(self.old, {"limits": {"time_ms": 4}}, 4)
        self.assertEqual(len(calls), 1)

    def test_paced_batch_completes_under_the_worker_minute_limit(self):
        now = [0]
        admissions = []

        def advance(seconds):
            now[0] += max(1, round(seconds * 1_000_000_000))

        def limited_execute(handler):
            handler.rfile.read(int(handler.headers["Content-Length"]))
            if admissions and now[0] - admissions[0] >= 60_000_000_000:
                admissions.clear()
            if len(admissions) == 60:
                return handler.reply(429, b'{"error":"principal_rate_limited"}', "application/json")
            admissions.append(now[0])
            handler.reply(200, b'event: result\ndata: {"status":"Accepted"}\n\n', "text/event-stream")

        body = {"limits": {"time_ms": 4}}
        with patch.object(self.server.RequestHandlerClass, "do_POST", limited_execute), \
                patch("aonohako.http_fleet.monotonic_ns", side_effect=lambda: now[0]), \
                patch("aonohako.http_fleet.sleep", side_effect=advance):
            for _ in range(60):
                self.client.execute(self.old, body, 4)
            with self.assertRaisesRegex(ProtocolError, "HTTP 429"):
                self.client.execute(self.old, body, 4)
            admissions.clear()
            paced = HTTPWorker(self.client.origin, lambda: {}, max_execute_requests_per_minute=54)
            for _ in range(240 * 3 + 8 + 6):
                self.assertEqual(paced.execute(self.old, body, 4)["status"], "Accepted")

    def test_interrupted_chunked_calibration_is_a_protocol_failure(self):
        def interrupted(handler):
            handler.rfile.read(int(handler.headers["Content-Length"]))
            handler.send_response(200)
            handler.send_header(INSTANCE, handler.server.epoch)
            handler.send_header("Content-Type", "application/json")
            handler.send_header("Transfer-Encoding", "chunked")
            handler.end_headers()
            handler.wfile.write(b'100\r\n{"probes":')
            handler.close_connection = True

        standard = HTTPWorker(self.client.origin, lambda: {}, runtime_profile="standard-v1")
        with patch.object(self.server.RequestHandlerClass, "do_POST", interrupted):
            with self.assertRaisesRegex(ProtocolError, "incomplete or invalid HTTP response"):
                standard.component_probes(self.old, 0)

    def test_standard_profile_requires_a_bound_receipt_and_exact_runtime_settings(self):
        standard = HTTPWorker(self.client.origin, lambda: {}, runtime_profile="standard-v1")
        with self.assertRaises(ProtocolError):
            standard.probes(self.old, 2)
        self.assertEqual(self.server.last, {"slot": 2, "runtime_profile": "standard-v1"})
        expected = dict(runtime_profile="standard-v1", thp_disabled=1, pypy_nursery_bytes=4194304)
        self.server.receipt = STANDARD_REFERENCE_RECEIPT
        self.server.attestation = expected
        self.assertEqual(standard.probes(self.old, 2), {"x": [3, 4, 5]})
        with self.assertRaises(ProtocolError):
            self.client.probes(self.old, 2)
        for field, values in (("runtime_profile", (None, "other")),
                              ("thp_disabled", (None, False, True, "1", 0)),
                              ("pypy_nursery_bytes", (None, 4194304.0, 264241152))):
            for value in values:
                with self.subTest(field=field, value=value):
                    self.server.attestation = expected.copy()
                    if value is None:
                        del self.server.attestation[field]
                    else:
                        self.server.attestation[field] = value
                    with self.assertRaises(ProtocolError):
                        standard.probes(self.old, 2)
        self.server.attestation = expected
        self.server.receipt = REFERENCE_RECEIPT
        with self.assertRaises(ProtocolError):
            standard.probes(self.old, 2)
        with self.assertRaises(ProtocolError):
            self.client.probes(self.old, 2)
        for field in ("thp_disabled", "pypy_nursery_bytes"):
            self.server.attestation = {field: expected[field]}
            with self.subTest(mixed=field), self.assertRaises(ProtocolError):
                self.client.probes(self.old, 2)
        self.server.epoch = self.new
        with self.assertRaises(InstanceChanged):
            standard.probes(self.old, 2)

    def test_standard_cli_selects_its_reference_five_workers_and_second_rank(self):
        with TemporaryDirectory() as tmp:
            configs = Path(tmp) / "workers.json"
            urls = [f"https://slot{i}.example.org" for i in range(5)]
            configs.write_text(json.dumps([{"url": url} for url in urls]))
            req = Path(tmp) / "request.json"
            req.write_text('{"limits":{"time_ms":4}}')
            args = ["http_fleet", "--clock", "standard-v1", "--workers", str(configs),
                    "--max-execute-requests-per-minute", "54", str(req)]
            with patch.object(sys, "argv", args), patch("aonohako.http_fleet.FleetClock") as clock:
                clock.return_value.judge.return_value = Mock(status="Accepted", within_limit=True,
                    launches=4, restarts=0, instances=("a", "b", "c", "d", "e"))
                with redirect_stdout(StringIO()):
                    self.assertEqual(main(), 0)
                reference, workers = clock.call_args.args
                self.assertEqual(clock.call_args.kwargs, {"worker_rank": 2})
                self.assertEqual(reference, fixed_reference("standard-v1"))
                self.assertNotEqual(reference, fixed_reference())
                self.assertEqual([w.origin for w in workers], urls)
                self.assertTrue(all(w.runtime_profile == "standard-v1" for w in workers))
                self.assertTrue(all(w._execute_interval_ns == 1_111_111_112 for w in workers))

    def test_component_cli_full_bound_five_worker_receipts_and_censored_watchdog(self):
        fixed = json.loads((PYTHON / "aonohako/component_reference.json").read_bytes())["medians"]
        pairs = {k: [v, v, v] for k, v in fixed.items()}
        totals = {k: [sum(v.values())] * 3 for k, v in fixed.items()}
        servers = []
        try:
            for i in range(5):
                server = ThreadingHTTPServer(("127.0.0.1", 0), self.server.RequestHandlerClass)
                thread = Thread(target=server.serve_forever, daemon=True)
                servers.append((server, thread))
                server.epoch = f"{i:032x}"
                server.receipt = STANDARD_REFERENCE_RECEIPT
                server.attestation = dict(runtime_profile="standard-v1", thp_disabled=1, pypy_nursery_bytes=4194304,
                                          component_probes=pairs, probes=totals)
                server.runs = []
                server.execute_receipt = dict(status="Accepted", verdict_source="stdout", exit_code=0, cpu_time_ns=900000,
                    cpu_accounting=dict(selected_source="wait_rusage", wait_target_ns=900000, wait_user_ns=900000,
                        wait_system_ns=100000, wait_max_rss_kb=40, wait_minor_faults=0, rusage_baseline_ns=100000,
                        rusage_baseline_user_ns=90000, rusage_baseline_system_ns=10000))
                thread.start()
            with TemporaryDirectory() as directory:
                cfg, req = Path(directory) / "workers.json", Path(directory) / "request.json"
                cfg.write_text(json.dumps([{"url": f"http://127.0.0.1:{s.server_port}"} for s, _ in servers]))
                req.write_text(json.dumps({"limits": {"time_ms": 1}, "emit_logs": False}))
                argv = ["http_fleet", "--clock", "component-v1", "--raw-watchdog-ms", "100", "--workers", str(cfg), str(req)]
                with patch.dict("os.environ", {"AONOHAKO_API_BEARER_TOKEN": "local-test"}), patch.object(sys, "argv", argv):
                    output = StringIO()
                    with redirect_stdout(output):
                        self.assertEqual(main(), 0)
                    out = json.loads(output.getvalue())
                    self.assertEqual((out["status"], out["launches"], out["reference_cpu_ns"]), ("Accepted", 15, [1000000, 1]))
                    expected_requests = [{"limits": {"time_ms": 100}, "emit_logs": True}] * 3
                    for server, _ in servers:
                        self.assertEqual(server.runs, expected_requests)
                        server.runs.clear()
                    expected = out
                    rendezvous = Barrier(5, timeout=3)
                    active = set()
                    overlap = []
                    lock = Lock()

                    def simultaneous(slot):
                        with lock:
                            if slot in active:
                                overlap.append(slot)
                            active.add(slot)
                        rendezvous.wait()
                        with lock:
                            active.remove(slot)

                    for slot, (server, _) in enumerate(servers):
                        server.before_execute = lambda slot=slot: simultaneous(slot)
                    argv.append("--parallel-workers")
                    output = StringIO()
                    with redirect_stdout(output):
                        self.assertEqual(main(), 0)
                    self.assertEqual(json.loads(output.getvalue()), expected)
                    self.assertEqual(overlap, [])
                    for server, _ in servers:
                        self.assertEqual(server.runs, expected_requests)
                        server.before_execute = None
                        server.runs.clear()

                    clock_arg = argv.index("component-v1")
                    scaled_target = Fraction(900000 * 226406048977406677027924363695616000,
                                             237182194276498343776826736987987937)
                    for name, factor in [("component-target-v2", Fraction(39, 40)), ("component-target-v1", 1)]:
                        argv[clock_arg] = name
                        output = StringIO()
                        with self.subTest(clock=name), redirect_stdout(output):
                            self.assertEqual(main(), 0)
                            self.assertEqual(json.loads(output.getvalue())["reference_cpu_ns"],
                                             list((scaled_target * factor).as_integer_ratio()))

                    argv[clock_arg] = "component-startup-v1"
                    native_request = json.loads(req.read_bytes())
                    native_request["lang"] = "CPP20"
                    req.write_text(json.dumps(native_request))
                    for server, _ in servers:
                        server.execute_receipt["cpu_accounting"].update(minor_faults_baseline=0, wait_target_minor_faults=0)
                    output = StringIO()
                    with redirect_stdout(output):
                        self.assertEqual(main(), 0)
                    exact = Fraction((470_385 + 337_356) * 900_000, 1_000_000) + 415_278
                    measured = json.loads(output.getvalue())
                    self.assertEqual((measured["status"], measured["reference_cpu_ns"]),
                                     ("Time Limit Exceeded", list(exact.as_integer_ratio())))
                    self.assertNotIn("reference_cpu_lower_bound_ns", measured)
                    argv[clock_arg] = "component-target-v1"

                    servers[2][0].execute_receipt.update(status="Time Limit Exceeded", reason="wall time limit exceeded")
                    output = StringIO()
                    with redirect_stdout(output):
                        self.assertEqual(main(), 2)
                    out = json.loads(output.getvalue())
                    self.assertEqual(out["status"], "Unavailable")
                    self.assertEqual(out["native_result"]["status"], "Time Limit Exceeded")
                    servers[2][0].execute_receipt.update(status="Accepted")
                    servers[2][0].execute_receipt.pop("reason")
                    servers[3][0].execute_receipt["stdout"] = "inconsistent"
                    output = StringIO()
                    with redirect_stdout(output):
                        self.assertEqual(main(), 2)
                    out = json.loads(output.getvalue())
                    self.assertEqual(out["status"], "Unavailable")
                    self.assertIn("inconsistent completed native outputs", out["reason"])
                    servers[3][0].execute_receipt.pop("stdout")

                    normal = [server.execute_receipt for server, _ in servers]
                    for server, _ in servers:
                        old = server.execute_receipt
                        audit = dict(old["cpu_accounting"], wait_target_ns=101_000_000,
                                     wait_user_ns=101_000_000, wait_system_ns=100_000)
                        server.execute_receipt = dict(old, status="Time Limit Exceeded", verdict_source="cpu_time",
                                                      reason="cpu time limit exceeded", cpu_time_ns=101_000_000,
                                                      cpu_accounting=audit)
                    output = StringIO()
                    with redirect_stdout(output):
                        self.assertEqual(main(), 0)
                    cutoff = json.loads(output.getvalue())
                    self.assertEqual((cutoff["status"], cutoff["reference_cpu_ns"], cutoff["launches"]),
                                     ("Time Limit Exceeded", None, 15))
                    self.assertEqual(Fraction(*cutoff["reference_cpu_lower_bound_ns"]),
                                     scaled_target * Fraction(100_910_000, 900_000))
                    for (server, _), original in zip(servers, normal):
                        server.execute_receipt = original

                    argv[argv.index("component-target-v1")] = "component-v1"
                    active.clear()
                    entered = set()
                    discovery_overlaps = []
                    rendezvous = Barrier(5, timeout=3)
                    changed = "f" * 32

                    def first_attempt(slot, server):
                        with lock:
                            if slot in entered:
                                return
                            entered.add(slot)
                            active.add(slot)
                        rendezvous.wait()
                        if slot == 2:
                            server.epoch = changed
                        else:
                            # The old HTTP requests stay in flight while slot 2 reports replacement.
                            sleep(0.08)
                        with lock:
                            active.remove(slot)

                    def discover():
                        with lock:
                            if active:
                                discovery_overlaps.append(set(active))

                    for slot, (server, _) in enumerate(servers):
                        server.runs.clear()
                        server.before_execute = lambda slot=slot, server=server: first_attempt(slot, server)
                        server.on_discover = discover
                    output = StringIO()
                    with redirect_stdout(output):
                        self.assertEqual(main(), 0)
                    out = json.loads(output.getvalue())
                    self.assertEqual((out["reference_cpu_ns"], out["status"]), ([1000000, 1], "Accepted"))
                    self.assertEqual((out["restarts"], out["instances"][2]), (1, changed))
                    self.assertEqual(out["launches"], sum(len(server.runs) for server, _ in servers))
                    self.assertGreaterEqual(out["launches"], 19)
                    self.assertEqual(discovery_overlaps, [])
        finally:
            for server, thread in servers:
                server.shutdown()
                thread.join()
                server.server_close()

    def test_clock_discovery_rejects_ambiguous_profiles_and_supports_old_workers(self):
        try:
            for headers, expected in (([], None), (["milan-7b13-pinned-v1"], "milan-7b13-pinned-v1")):
                self.server.clock_profiles = headers
                self.assertEqual(self.client.clock_identity(), (self.server.epoch, expected))
                self.assertEqual(self.client.identity(), self.server.epoch)
            self.server.clock_profiles = ["milan-7b13-pinned-v1"] * 2
            with self.assertRaises(ProtocolError):
                self.client.clock_identity()
        finally:
            self.server.clock_profiles = []

    def test_changed_worker_does_not_return_a_native_receipt(self):
        self.server.epoch = self.new
        with self.assertRaises(InstanceChanged):
            self.client.execute(self.old, {"limits":{"time_ms":1}}, 2)
        self.assertIsNone(self.server.last)
        self.assertEqual(self.client.identity(), self.new)

    def test_native_stdout_carried_only_by_sse_is_available_for_repeat_checks(self):
        def event(name, value):
            return b"event: " + name + b"\ndata: " + json.dumps(value).encode() + b"\n\n"
        logs = (event(b"log", {"stream": "stdout", "chunk": "A"})
                + event(b"log", {"stream": "stderr", "chunk": "diagnostic"})
                + event(b"log", {"stream": "stdout", "chunk": "B\n"}))
        for terminal in ({"status": "Wrong Answer"}, {"status": "Wrong Answer", "stdout": "AB\n"}):
            observed = _terminal(BytesIO(logs + event(b"result", terminal)))
            self.assertEqual(observed["stdout"], "AB\n")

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

    def test_cli_reports_exact_fraction_and_null_only_when_requested(self):
        with TemporaryDirectory() as directory:
            workers = Path(directory) / "workers.json"
            workers.write_text(json.dumps([{"url": f"https://slot{i}.example.org"} for i in range(5)]))
            body = Path(directory) / "request.json"
            body.write_text(json.dumps({"limits": {"time_ms": 8}}))
            for report, duration in ((True, Fraction(17, 3)), (True, None), (False, None)):
                expected = Mock(status="Time Limit Exceeded" if duration is None and report else "Accepted",
                                within_limit=duration is not None or not report, launches=6, restarts=0,
                                instances=("worker",), reference_cpu_ns=duration)
                args = ["http_fleet", "--workers", str(workers), str(body)]
                if report:
                    args.insert(1, "--report-time")
                out = StringIO()
                with (self.subTest(report=report, duration=duration), patch.object(sys, "argv", args),
                      patch("aonohako.http_fleet.FleetClock") as clock, redirect_stdout(out)):
                    clock.return_value.judge.return_value = expected
                    self.assertEqual(main(), 0)
                    clock.return_value.judge.assert_called_once_with({"limits": {"time_ms": 8}}, 8,
                                                                    report_time=report)
                    result = json.loads(out.getvalue())
                    if report:
                        self.assertEqual(result["reference_cpu_ns"], [17, 3] if duration else None)
                    else:
                        self.assertNotIn("reference_cpu_ns", result)

    def test_cli_selects_one_matched_worker_without_loading_probe_reference(self):
        with TemporaryDirectory() as directory:
            workers = Path(directory) / "workers.json"
            workers.write_text('[{"url":"https://slot.example.org"}]')
            request = Path(directory) / "request.json"
            body = {"limits": {"time_ms": 12}}
            request.write_text(json.dumps(body))
            args = ["http_fleet", "--clock", "milan", "--report-time", "--workers", str(workers), str(request)]
            output = StringIO()
            with (patch.object(sys, "argv", args), patch("aonohako.http_fleet.fixed_reference") as reference,
                  patch("aonohako.http_fleet.judge_milan") as judge, redirect_stdout(output)):
                judge.return_value = Mock(status="Accepted", within_limit=True, launches=3, restarts=0,
                                          instances=("worker",), reference_cpu_ns=Fraction(7, 2))
                self.assertEqual(main(), 0)
            supplied, submission, limit = judge.call_args.args
            self.assertEqual(([w.origin for w in supplied], submission, limit), (["https://slot.example.org"], body, 12))
            reference.assert_not_called()
            self.assertEqual(json.loads(output.getvalue())["reference_cpu_ns"], [7, 2])

    def test_cli_returns_machine_readable_unavailability_without_executing(self):
        with TemporaryDirectory() as directory:
            workers = Path(directory) / "workers.json"
            workers.write_text(json.dumps([{"url": self.client.origin, "bearer_env": ""}]))
            request = Path(directory) / "submission.json"
            request.write_text('{"limits":{"time_ms":80}}')
            args = ["http_fleet", "--clock", "milan", "--report-time", "--workers", str(workers), str(request)]
            output = StringIO()
            with patch.object(sys, "argv", args), redirect_stdout(output):
                self.assertEqual(main(), 2)
            row = json.loads(output.getvalue())
            self.assertEqual((row["request"], row["status"]), (str(request), "Unavailable"))
            self.assertIn("no enrolled worker", row["reason"])
            self.assertNotIn("reference_cpu_ns", row)
            self.assertIsNone(self.server.last)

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
