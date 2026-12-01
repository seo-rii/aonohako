"""Decide a single common CPU threshold with the frozen five-worker clock."""
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction
from math import ceil

from .clock_model import Calibration, selected_workers

# Aonohako's native /execute limit in internal/runvalidation/validation.go.
MAX_RAW_LIMIT_MS = 600_000
NON_NATIVE_FIELDS = frozenset({
    "raw_cpu_time_ms", "raw_cpu_time_ns", "cpu_time_normalization", "cpu_time_sampling",
    "communication_cpu_by_role", "started_participants", "steps", "match", "score",
})


@dataclass(frozen=True)
class RunRequest:
    slot: int
    repetition: int
    raw_limit_ms: int


@dataclass(frozen=True)
class BoundResult:
    """The transport binds a checked native worker response to this invocation."""
    request: RunRequest
    result: Mapping


@dataclass(frozen=True)
class TimingDecision:
    within_limit: bool
    launches: int


class TimingUnavailable(ValueError):
    """A native response cannot cast a CPU vote. Its original result is available."""

    def __init__(self, reason: str, response: BoundResult):
        super().__init__(reason)
        self.response = response


def _receipt_vote(request: RunRequest, response: BoundResult, scale: Fraction,
                  limit_ns: Fraction) -> bool:
    if not isinstance(response, BoundResult) or response.request is not request:
        raise TimingUnavailable("response is not bound to this invocation", response)
    result = response.result
    if (not isinstance(result, Mapping) or NON_NATIVE_FIELDS.intersection(result)
            or any(isinstance(key, str) and key.startswith("work_measurement") for key in result)):
        raise TimingUnavailable("expected an ordinary, unnormalized native worker result", response)
    cpu_ns = result.get("cpu_time_ns")
    audit = result.get("cpu_accounting")
    if (type(cpu_ns) is not int or cpu_ns <= 0 or not isinstance(audit, Mapping)
            or audit.get("selected_source") != "wait_rusage"
            or type(audit.get("wait_target_ns")) is not int or audit["wait_target_ns"] != cpu_ns):
        raise TimingUnavailable("expected a positive exact native wait_rusage measurement", response)
    status = result.get("status")
    if status == "Time Limit Exceeded":
        if (result.get("verdict_source") == "cpu_time" and result.get("reason") == "cpu time limit exceeded"
                and cpu_ns > request.raw_limit_ms * 1_000_000):
            return False
        raise TimingUnavailable("worker did not report crossing the requested native CPU cutoff", response)
    if (status in ("Accepted", "Wrong Answer") and result.get("verdict_source") == "stdout"
            and type(result.get("exit_code")) is int and result["exit_code"] == 0):
        if cpu_ns > request.raw_limit_ms * 1_000_000:
            raise TimingUnavailable("normal completion contradicts the requested raw CPU cutoff", response)
        return scale * cpu_ns <= limit_ns
    raise TimingUnavailable(f"no CPU vote for {status!r}", response)


def _majority(votes: Iterable[bool], needed: int) -> bool:
    counts = [0, 0]
    for vote in votes:
        counts[vote] += 1
        if counts[vote] == needed:
            return vote
    raise AssertionError("incomplete vote schedule")


def decide(calibrated: Sequence[Calibration], limit_ns: int | Fraction,
           launch: Callable[[RunRequest], BoundResult], *, selection: str = "ranked") -> TimingDecision:
    """Call launch serially with a fresh request until the threshold is decided.

    The caller checks the enrolled identity, exact request body and native CPU
    settings and binds the result to the original request object. Callback
    failures and ambiguous worker results abort the decision.
    """
    if (type(limit_ns) is not int and not isinstance(limit_ns, Fraction)) or limit_ns <= 0:
        raise ValueError("expected a positive integer or rational threshold in nanoseconds")
    selected = selected_workers(calibrated, selection=selection)
    limits = [ceil(limit_ns / (worker.scale * 1_000_000)) for worker in selected]
    if any(raw_ms > MAX_RAW_LIMIT_MS for raw_ms in limits):
        raise ValueError("a selected worker's raw CPU cutoff exceeds the /execute limit")
    launches = 0

    def worker_vote(worker: Calibration, raw_ms: int) -> bool:
        def one_run(rep: int) -> bool:
            nonlocal launches
            request = RunRequest(worker.slot, rep, raw_ms)
            response = launch(request)
            launches += 1
            return _receipt_vote(request, response, worker.scale, limit_ns)

        return _majority((one_run(rep) for rep in range(3)), 2)

    within_limit = _majority((worker_vote(w, raw_ms) for w, raw_ms in zip(selected, limits)), 3)
    return TimingDecision(within_limit, launches)
