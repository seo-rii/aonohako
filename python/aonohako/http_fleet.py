"""Run experimental native timing trials on a calibrated fleet or a matched Milan worker."""
import argparse
from hashlib import sha256
from http import HTTPStatus
from http.client import HTTPException
import json
import os
from pathlib import Path
import re
import sys
from threading import Lock
from time import monotonic_ns, sleep
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .component import COMPONENT_CLOCKS, ComponentFleetClock
from .fleet import FleetClock, FleetUnavailable, InstanceChanged, TimingUnavailable
from .milan import judge_milan

INSTANCE = "X-Aonohako-Worker-Instance"
CLOCK_PROFILE = "X-Aonohako-Worker-Clock-Profile"
REFERENCE_RECEIPT = "bb1f1c74595e6b6509e12a0cc60043090740112d6b5b070a22a619dd013fe038"
REFERENCE_FILE = "e409d9fb87bf1acb06f57143e07be585c3f1ac12b69cc7afeb9c1e86abb70331"
STANDARD_PROFILE = "standard-v1"
STANDARD_REFERENCE_RECEIPT = "59509e48287d0eefed16f42d13f1fd24bac33166625876ae6d19d60cb369071b"
STANDARD_REFERENCE_FILE = "458fd8a4c2852187b3d252f4e591c77cd67a0979db7a1246dbea4a976a4d07c5"
STANDARD_NURSERY_BYTES = 4 * 1024 * 1024
MAX_EVENT = 64 << 20
MAX_STREAM = 128 << 20
NANOSECONDS_PER_SECOND = 1_000_000_000


class ProtocolError(ValueError):
    """The endpoint did not produce an eligible, bound worker response."""


def fixed_reference(runtime_profile=None):
    if runtime_profile == STANDARD_PROFILE:
        name, file_hash, receipt = "standard_reference.json", STANDARD_REFERENCE_FILE, STANDARD_REFERENCE_RECEIPT
    elif runtime_profile is None:
        name, file_hash, receipt = "milan_reference.json", REFERENCE_FILE, REFERENCE_RECEIPT
    else:
        raise ValueError("unknown calibration profile")
    raw = Path(__file__).with_name(name).read_bytes()
    if sha256(raw).hexdigest() != file_hash:
        raise ProtocolError("fixed Milan reference does not match its published export")
    data = json.loads(raw)
    if data["source"]["receipt_sha256"] != receipt:
        raise ProtocolError("unexpected reference receipt")
    return dict(zip(data["control_keys"], data["reference"], strict=True))


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _terminal(response):
    """Read one complete native SSE result, respecting Aonohako's wire limits."""
    event, parts, used, total, result = b"", [], 0, 0, None
    stdout = []
    while True:
        line = response.readline(MAX_EVENT + 1)
        total += len(line)
        if len(line) > MAX_EVENT or total > MAX_STREAM:
            raise ProtocolError("execute stream exceeds native bounds")
        if not line and (event or parts):
            raise ProtocolError("incomplete execute event at end of stream")
        value = line.rstrip(b"\r\n")
        if not value:
            if event or parts:
                if result is not None:
                    raise ProtocolError("unexpected event after terminal result")
                if event == b"result":
                    result = json.loads(b"\n".join(parts))
                    if not isinstance(result, dict) or not isinstance(result.get("status"), str):
                        raise ProtocolError("invalid native result")
                elif event == b"log":
                    log = json.loads(b"\n".join(parts))
                    if not isinstance(log, dict):
                        raise ProtocolError("invalid native log event")
                    if log.get("stream") == "stdout":
                        if not isinstance(log.get("chunk"), str):
                            raise ProtocolError("invalid native stdout chunk")
                        stdout.append(log["chunk"])
                event, parts, used = b"", [], 0
            if not line:
                break
        elif not value.startswith(b":"):
            field, _, data = value.partition(b":")
            data = data.removeprefix(b" ")
            if field == b"event":
                event = data
            elif field == b"data":
                used += len(data) + 1
                if used > MAX_EVENT:
                    raise ProtocolError("execute event exceeds native bounds")
                parts.append(data)
    if result is None:
        raise ProtocolError("execute stream ended without a result")
    if stdout and "stdout" not in result:
        result["stdout"] = "".join(stdout)
    return result


def _worker_id(headers):
    values = headers.get_all(INSTANCE, [])
    if len(values) != 1 or not re.fullmatch("[a-f0-9]{32}", values[0]):
        raise ProtocolError("missing or invalid native worker identity")
    return values[0]


class HTTPWorker:
    """A direct native endpoint. headers() may refresh credentials on each call."""
    def __init__(self, origin, headers, *, timeout=180, runtime_profile=None, max_execute_requests_per_minute=None):
        url = urlsplit(origin)
        loopback = url.hostname in ("localhost", "127.0.0.1", "::1")
        if (not url.hostname or url.username is not None or url.password is not None
                or url.path not in ("", "/") or url.query or url.fragment
                or (url.scheme != "https" and not (loopback and url.scheme == "http"))):
            raise ValueError("expected a worker HTTPS origin or a loopback HTTP origin")
        if runtime_profile not in (None, STANDARD_PROFILE):
            raise ValueError("unknown worker calibration profile")
        rate = max_execute_requests_per_minute
        if rate is not None and (type(rate) is not int or rate <= 0):
            raise ValueError("max_execute_requests_per_minute must be a positive integer")
        self.runtime_profile = runtime_profile
        self.origin = origin.rstrip("/")
        self.headers = headers
        self.timeout = timeout
        self.opener = build_opener(_NoRedirect())
        self._execute_interval_ns = (60 * NANOSECONDS_PER_SECOND + rate - 1) // rate if rate else 0
        self._next_execute_ns = None
        self._execute_lock = Lock()

    def _request(self, path, expected=None, body=None, *, with_profile=False):
        try:
            if path == "/execute" and self._execute_interval_ns:
                with self._execute_lock:
                    return self._exchange(path, expected, body, with_profile, pace=True)
            return self._exchange(path, expected, body, with_profile)
        except HTTPException as error:
            raise ProtocolError(f"{path}: incomplete or invalid HTTP response") from error

    def _exchange(self, path, expected, body, with_profile, *, pace=False):
        if pace:
            now = monotonic_ns()
            while self._next_execute_ns is not None and now < self._next_execute_ns:
                sleep((self._next_execute_ns - now) / NANOSECONDS_PER_SECOND)
                now = monotonic_ns()
        headers = dict(self.headers())
        encoded = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            encoded = json.dumps(body, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
        if expected is not None:
            headers[INSTANCE] = expected
        request = Request(self.origin + path, data=encoded, headers=headers)
        if pace:
            self._next_execute_ns = monotonic_ns() + self._execute_interval_ns
        try:
            response = self.opener.open(request, timeout=self.timeout)
        except HTTPError as error:
            with error:
                if error.code == HTTPStatus.PRECONDITION_FAILED and expected is not None:
                    current = _worker_id(error.headers)
                    payload = json.loads(error.read(4096))
                    if current != expected and payload.get("error") == "worker_instance_changed":
                        raise InstanceChanged("worker changed during a bound request") from error
                raise ProtocolError(f"{path} returned HTTP {error.code}") from error
        with response:
            current = _worker_id(response.headers)
            if expected is not None and current != expected:
                raise ProtocolError("successful response did not echo its request's instance")
            if path == "/internal/worker-instance":
                if response.status != 204:
                    raise ProtocolError("unexpected worker discovery status")
                if with_profile:
                    profiles = response.headers.get_all(CLOCK_PROFILE, [])
                    if len(profiles) > 1:
                        raise ProtocolError("ambiguous worker clock profile")
                    return current, profiles[0] if profiles else None
                return current
            if response.status != 200:
                raise ProtocolError(f"unexpected status {response.status}")
            kind = response.headers.get_content_type()
            if path == "/execute" and kind == "text/event-stream":
                return _terminal(response)
            if path == "/internal/clock-probes" and kind == "application/json":
                raw = response.read((1 << 20) + 1)
                if len(raw) > 1 << 20:
                    raise ProtocolError("oversized calibration result")
                data = json.loads(raw)
                if not isinstance(data, dict) or not isinstance(data.get("probes"), dict):
                    raise ProtocolError("malformed worker calibration result")
                if self.runtime_profile == STANDARD_PROFILE:
                    if (data.get("runtime_profile") != STANDARD_PROFILE
                            or data.get("reference_sha256") != STANDARD_REFERENCE_RECEIPT
                            or type(data.get("thp_disabled")) is not int or data["thp_disabled"] != 1
                            or type(data.get("pypy_nursery_bytes")) is not int
                            or data["pypy_nursery_bytes"] != STANDARD_NURSERY_BYTES):
                        raise ProtocolError("worker did not attest the standard-v1 calibration and runtime")
                elif (data.get("reference_sha256") != REFERENCE_RECEIPT or data.get("runtime_profile") is not None
                      or data.get("thp_disabled") is not None or data.get("pypy_nursery_bytes") is not None):
                    raise ProtocolError("worker used a different calibration reference")
                if body.get("include_component_probes"):
                    parts = data.get("component_probes")
                    if not isinstance(parts, dict):
                        raise ProtocolError("worker omitted the requested user/system calibration")
                    return data["probes"], parts
                return data["probes"]
            raise ProtocolError(f"unexpected content type for {path}")

    def identity(self):
        return self._request("/internal/worker-instance")

    def clock_identity(self):
        return self._request("/internal/worker-instance", with_profile=True)

    def probes(self, expected_instance, slot):
        body = {"slot": slot}
        if self.runtime_profile is not None:
            body["runtime_profile"] = self.runtime_profile
        return self._request("/internal/clock-probes", expected_instance, body)

    def component_probes(self, expected_instance, slot):
        if self.runtime_profile != STANDARD_PROFILE:
            raise ProtocolError("component probes require a standard-v1 worker")
        return self._request("/internal/clock-probes", expected_instance,
                             {"slot": slot, "runtime_profile": STANDARD_PROFILE, "include_component_probes": True})

    def execute(self, expected_instance, submission, raw_limit_ms):
        _request_limit(submission)
        body = dict(submission, limits=dict(submission["limits"], time_ms=raw_limit_ms))
        return self._request("/execute", expected_instance, body)


def _headers(config):
    names = {"Authorization": config.get("bearer_env", "AONOHAKO_API_BEARER_TOKEN"),
             "X-Serverless-Authorization": config.get("identity_token_env")}
    return {header: "Bearer " + os.environ[name] for header, name in names.items() if name}


def _request_limit(body):
    if not isinstance(body, dict) or not isinstance(body.get("limits"), dict):
        raise ValueError("expected a native execute body with limits")
    unsupported = ("spj", "interactor", "communication", "steps", "programs", "pipeline", "ignore_tle",
                   "stdin_url", "expected_stdout_url")
    if any(body.get(k) for k in unsupported) or any(
            k.startswith("work_measurement") and v for k, v in body.items()):
        raise ValueError("expected a self-contained ordinary native stdout request")
    for binary in body.get("binaries") or ():
        if binary.get("data_url") and not binary.get("sha256"):
            raise ValueError("a remote binary requires a content digest for repeated execution")
    limit = body["limits"].get("time_ms")
    if type(limit) is not int or limit <= 0:
        raise ValueError("limits.time_ms must be a positive integer")
    return limit


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--clock", choices=("fleet", "milan", STANDARD_PROFILE, *COMPONENT_CLOCKS), default="fleet",
                        help="use the regular fleet, a matched Milan worker or an experimental standardized fleet")
    parser.add_argument("--raw-watchdog-ms", type=int, help="explicit native CPU watchdog for component clocks, in milliseconds")
    parser.add_argument("--parallel-workers", action="store_true",
                        help="run component clock worker slots concurrently, with serial repetitions per worker")
    parser.add_argument("--max-execute-requests-per-minute", type=int,
                        help="space /execute launches under a per-worker request rate")
    parser.add_argument("--report-time", action="store_true",
                        help="include common CPU time for within-limit submissions")
    parser.add_argument("--workers", required=True, type=Path, help="JSON array of worker configurations in enrollment order")
    parser.add_argument("requests", nargs="+", type=Path, help="ordinary /execute request files, in judging order")
    args = parser.parse_args()
    try:
        configs = json.loads(args.workers.read_bytes())
        if not isinstance(configs, list) or not configs:
            raise ValueError("at least one worker configuration is required")
        if args.clock != "milan" and len(configs) != 5:
            raise ValueError("five worker configurations are required")
        component = args.clock in COMPONENT_CLOCKS
        if component != (args.raw_watchdog_ms is not None):
            raise ValueError("--raw-watchdog-ms is required for component clocks and applies only to them")
        if args.parallel_workers and not component:
            raise ValueError("--parallel-workers applies only to component clocks")
        profile = STANDARD_PROFILE if (component or args.clock == STANDARD_PROFILE) else None
        workers = [HTTPWorker(c["url"], lambda c=c: _headers(c), runtime_profile=profile,
                              max_execute_requests_per_minute=args.max_execute_requests_per_minute) for c in configs]
        if len({w.origin for w in workers}) != len(workers):
            raise ValueError("expected distinct worker origins in enrollment order")
        clock = None
        if component:
            clock = ComponentFleetClock(workers, raw_watchdog_ms=args.raw_watchdog_ms,
                                        parallel_workers=args.parallel_workers, clock=args.clock)
        elif args.clock != "milan":
            clock = FleetClock(fixed_reference(profile), workers, worker_rank=2 if profile else 3)
        for name in args.requests:
            body = json.loads(name.read_bytes())
            limit_ms = _request_limit(body)
            if component:
                try:
                    verdict = clock.judge(body, limit_ms)
                except (FleetUnavailable, ProtocolError, OSError, ValueError) as exc:
                    row = dict(request=str(name), status="Unavailable", reason=str(exc))
                    if isinstance(exc, TimingUnavailable):
                        row["native_result"] = exc.response.result
                    print(json.dumps(row), flush=True)
                    return 2
            elif clock is None:
                try:
                    verdict = judge_milan(workers, body, limit_ms)
                except FleetUnavailable as exc:
                    print(json.dumps(dict(request=str(name), status="Unavailable", reason=str(exc))), flush=True)
                    return 2
            else:
                verdict = clock.judge(body, limit_ms, report_time=args.report_time)
            row = dict(request=str(name), status=verdict.status, within_limit=verdict.within_limit,
                       launches=verdict.launches, restarts=verdict.restarts, instances=verdict.instances)
            if args.report_time or component:
                time = verdict.reference_cpu_ns
                row["reference_cpu_ns"] = None if time is None else time.as_integer_ratio()
            if component and verdict.reference_cpu_lower_bound_ns is not None:
                row["reference_cpu_lower_bound_ns"] = verdict.reference_cpu_lower_bound_ns.as_integer_ratio()
            print(json.dumps(row), flush=True)
    except TimingUnavailable as exc:
        native = exc.response.result
        print(json.dumps(dict(status="Unavailable", native_result=native, reason=str(exc))), flush=True)
        return 2
    except (FleetUnavailable, KeyError, OSError, TypeError, ValueError) as exc:
        print(f"fleet clock unavailable: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
