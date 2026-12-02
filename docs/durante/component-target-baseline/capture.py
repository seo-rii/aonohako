"""Record the stock SDK on five commissioned and authenticated HTTP workers."""
from collections import Counter
from hashlib import sha256
from io import BytesIO
import json
from threading import Lock
import time
from urllib.parse import urlsplit


LARGE_STREAM_LIMIT = 32 << 20


def sha256_bytes(data):
    return sha256(data).hexdigest()


def capture(directory, reg, commissioned, cases, packet, artifacts, Clock, identity_header, terminal_sse):
    assert len(commissioned) == 5
    instances = tuple(meta["instance"] for _, meta in commissioned)
    assert len(set(instances)) == 5
    (directory / "enrollment.json").write_text(json.dumps([dict(meta, cohort="fresh") for _, meta in commissioned],
                                                       sort_keys=True) + "\n")
    workers = []
    lock = Lock()
    counts = Counter()
    current = ("warmup", None)
    ordinal = 0

    class Recorder:
        def __init__(self, slot, opener):
            self.slot, self.opener = slot, opener

        def open(self, req, timeout):
            start = time.monotonic_ns()
            path = urlsplit(req.full_url).path
            phase, block = current
            sent = req.data or b""
            headers = {key.lower(): value for key, value in req.header_items()}
            with self.opener.open(req, timeout=timeout) as reply:
                raw = reply.read(LARGE_STREAM_LIMIT + 1)
                assert len(raw) <= LARGE_STREAM_LIMIT
                response_headers, status = reply.headers, reply.status
            response_nonce = response_headers.get(identity_header)
            assert response_nonce == instances[self.slot]
            expect = headers.get(identity_header.lower())
            assert expect == (instances[self.slot] if path != "/internal/worker-instance" else None)
            assert status == (204 if path == "/internal/worker-instance" else 200)
            nonlocal ordinal
            report = {
                "cohort": "fresh", "phase": phase, "block": block, "rep": None, "mode": "parallel",
                "slot": self.slot, "path": path, "request_sha256": sha256_bytes(sent),
                "response_sha256": sha256_bytes(raw), "expected_instance": expect, "response_instance": response_nonce,
                "elapsed_ns": time.monotonic_ns() - start, "http_status": status,
            }
            if path == "/internal/clock-probes":
                assert phase == "warmup"
                report["body"] = json.loads(raw)
            elif path == "/execute":
                assert phase in reg["case_order"]
                result = terminal_sse(BytesIO(raw))
                expected = cases[phase]["expected"]
                if not isinstance(result.get("stdout"), str) or result["stdout"].encode() != expected:
                    raise ValueError(f"wrong output bytes for {phase} on slot {self.slot}")
                assert result["status"] == "Accepted" and result["verdict_source"] == "stdout" and result["exit_code"] == 0
                report["stdout_bytes"] = len(expected)
                report["stdout_sha256"] = sha256_bytes(expected)
                report["terminal"] = {name: result[name] for name in
                                      ("status", "verdict_source", "exit_code", "cpu_time_ns", "cpu_accounting")}
            else:
                assert path == "/internal/worker-instance"
            with lock:
                ordinal += 1
                report["ordinal"] = ordinal
                if path == "/execute":
                    report["rep"] = counts[(phase, block, path, self.slot)]
                    assert report["rep"] < 3
                journal.write(json.dumps(report, separators=(",", ":")) + "\n")
                journal.flush()
                counts[(phase, block, path, self.slot)] += 1
            stream = BytesIO(raw)
            stream.headers, stream.status = response_headers, status
            return stream

    for slot, (worker, meta) in enumerate(commissioned):
        assert meta["slot"] == slot
        worker.opener = Recorder(slot, worker.opener)
        workers.append(worker)

    client = Clock(workers, raw_watchdog_ms=reg["raw_watchdog_ms"], max_restarts=0, parallel_workers=True)
    decisions = []
    with (directory / "http.jsonl").open("x") as journal:
        started = time.monotonic_ns()
        with client._lock:
            assert client._snapshot() == instances
            baseline = [client._profile(slot, instance) for slot, instance in enumerate(instances)]
            assert client._snapshot() == instances
        (directory / "warmup.json").write_text(json.dumps({"cohort": "fresh", "elapsed_ns": time.monotonic_ns() - started},
                                                     sort_keys=True) + "\n")
        assert all(counts[("warmup", None, "/internal/clock-probes", slot)] == 1 for slot in range(5))
        for case in reg["case_order"]:
            ordinary_limit = reg["accepted_limit_ms"]
            request = packet.execute_request(case, cases[case], artifacts[case], limit_ms=ordinary_limit)
            for block in range(1):
                current = (case, block)
                start = time.monotonic_ns()
                result = client.judge(request, ordinary_limit, report_time=True)
                wall_ns = time.monotonic_ns() - start
                assert result.instances == instances and result.scales == tuple(baseline)
                assert result.restarts == 0 and result.launches == 15 and result.status == "Accepted" and result.within_limit
                assert all(counts[(case, block, "/execute", slot)] == 3 for slot in range(5))
                assert all(counts[(case, block, "/internal/clock-probes", slot)] == 0 for slot in range(5))
                row = {"cohort": "fresh", "case": case, "block": block, "elapsed_ns": wall_ns, "status": result.status,
                       "reference_cpu_ns": result.reference_cpu_ns.as_integer_ratio(),
                       "launches": result.launches, "restarts": result.restarts, "instances": list(result.instances),
                       "original_request_sha256": packet.fingerprint(request)}
                decisions.append(row)
                tmp = directory / "decisions.tmp"
                tmp.write_text(json.dumps(decisions, sort_keys=True) + "\n")
                tmp.replace(directory / "block-decisions.json")
    assert len(decisions) == len(reg["case_order"]) == 32
    assert sum(n for key, n in counts.items() if key[2] == "/execute") == 480
    print("Completed 32 stock SDK decisions and 480 native launches.", flush=True)
