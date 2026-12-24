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
    reference_cpu_ns: Fraction | None = None
    reference_cpu_lower_bound_ns: Fraction | None = None


class TimingUnavailable(ValueError):
    """A native response cannot cast a CPU vote. Its original result is available."""

    def __init__(self, reason: str, response: BoundResult):
        super().__init__(reason)
        self.response = response


def completed_output(receipt: BoundResult, previous: tuple[str, str] | None):
    result = receipt.result
    if not isinstance(result, Mapping) or result.get("status") not in ("Accepted", "Wrong Answer"):
        return previous
    # The native result omits an empty stdout.
    output = result.get("stdout", "")
    if not isinstance(output, str) or result.get("stdout_truncated") or result.get("stderr_truncated"):
        raise TimingUnavailable("incomplete completed native output", receipt)
    observed = result["status"], output
    if previous is not None and observed != previous:
        raise TimingUnavailable("inconsistent completed native outputs", receipt)
    return observed


def _process_peak_overlaps_wait(audit: Mapping, cpu_ns: int, wait_ns: int) -> bool:
    # Linux exports separate user and system timevals for getrusage and wait4.
    # Each discards up to 999 ns, even though the API expresses them in ns.
    ns_per_microsecond = 1_000
    fields = ("wait_user_ns", "wait_system_ns", "rusage_baseline_user_ns",
              "rusage_baseline_system_ns", "rusage_baseline_ns")
    if any(type(audit.get(key)) is not int or audit[key] < 0 or audit[key] % ns_per_microsecond
           for key in fields):
        return False
    user, system = audit["wait_user_ns"], audit["wait_system_ns"]
    pre_user, pre_system = audit["rusage_baseline_user_ns"], audit["rusage_baseline_system_ns"]
    baseline, process_baseline = audit["rusage_baseline_ns"], audit.get("process_clock_baseline_ns")
    peak = audit.get("process_clock_peak_ns")
    # The process baseline is sampled after the helper reports its rusage.
    # The last process-clock poll precedes exit, so its gross CPU must fit the
    # upper bound of the final user and system timevals.
    return (type(peak) is int and peak == cpu_ns and wait_ns <= peak
            and type(process_baseline) is int and process_baseline >= baseline
            and pre_user <= user and pre_system <= system and pre_user + pre_system == baseline
            and user + system - baseline == wait_ns
            and process_baseline + peak <= user + system + 2 * (ns_per_microsecond - 1))


def completed_cpu_ns(request: RunRequest, response: BoundResult, scale: Fraction) -> Fraction | None:
    if not isinstance(response, BoundResult) or response.request is not request:
        raise TimingUnavailable("response is not bound to this invocation", response)
    result = response.result
    if (not isinstance(result, Mapping) or NON_NATIVE_FIELDS.intersection(result)
            or any(isinstance(key, str) and key.startswith("work_measurement") for key in result)):
        raise TimingUnavailable("expected an ordinary, unnormalized native worker result", response)
    cpu_ns = result.get("cpu_time_ns")
    audit = result.get("cpu_accounting")
    if type(cpu_ns) is not int or cpu_ns <= 0 or not isinstance(audit, Mapping):
        raise TimingUnavailable("expected a positive exact native wait_rusage measurement", response)
    wait_ns = audit.get("wait_target_ns")
    if type(wait_ns) is not int or wait_ns <= 0:
        raise TimingUnavailable("expected a positive exact native wait_rusage measurement", response)
    status = result.get("status")
    completed = (status in ("Accepted", "Wrong Answer") and result.get("verdict_source") == "stdout"
                 and type(result.get("exit_code")) is int and result["exit_code"] == 0)
    source = audit.get("selected_source")
    if source != "wait_rusage" or wait_ns != cpu_ns:
        if not (completed and source == "process_clock"
                and not result.get("stdout_truncated") and not result.get("stderr_truncated")
                and _process_peak_overlaps_wait(audit, cpu_ns, wait_ns)):
            raise TimingUnavailable("expected a positive exact native wait_rusage measurement", response)
    if status == "Time Limit Exceeded":
        if (result.get("verdict_source") == "cpu_time" and result.get("reason") == "cpu time limit exceeded"
                and cpu_ns > request.raw_limit_ms * 1_000_000):
            return None
        raise TimingUnavailable("worker did not report crossing the requested native CPU cutoff", response)
    if completed:
        if cpu_ns > request.raw_limit_ms * 1_000_000:
            raise TimingUnavailable("normal completion contradicts the requested raw CPU cutoff", response)
        return scale * wait_ns
    raise TimingUnavailable(f"no CPU vote for {status!r}", response)


def _receipt_vote(request: RunRequest, response: BoundResult, scale: Fraction,
                  limit_ns: Fraction) -> bool:
    cpu = completed_cpu_ns(request, response, scale)
    return cpu is not None and cpu <= limit_ns


def _threshold(votes: Iterable[bool], passing: int, failing: int) -> bool:
    counts = [0, 0]
    for vote in votes:
        counts[vote] += 1
        if counts[vote] == (passing if vote else failing):
            return vote
    raise AssertionError("incomplete vote schedule")


def decide(calibrated: Sequence[Calibration], limit_ns: int | Fraction,
           launch: Callable[[RunRequest], BoundResult], *, selection: str = "ranked",
           report_time: bool = False, worker_rank: int = 3) -> TimingDecision:
    """Call launch serially with a fresh request until the threshold is decided.

    The caller checks the enrolled identity, exact request body and native CPU
    settings and binds the result to the original request object. Callback
    failures and ambiguous worker results abort the decision. Each worker casts
    its median-of-three vote. The one-based worker_rank selects the second or
    third of the five scaled medians. report_time returns this exact value for
    a within-limit result.
    """
    if (type(limit_ns) is not int and not isinstance(limit_ns, Fraction)) or limit_ns <= 0:
        raise ValueError("expected a positive integer or rational threshold in nanoseconds")
    if type(worker_rank) is not int or worker_rank not in (2, 3):
        raise ValueError("worker_rank must be 2 or 3")
    selected = selected_workers(calibrated, selection=selection)
    limits = [ceil(limit_ns / (worker.scale * 1_000_000)) for worker in selected]
    if any(raw_ms > MAX_RAW_LIMIT_MS for raw_ms in limits):
        raise ValueError("a selected worker's raw CPU cutoff exceeds the /execute limit")
    failures_needed = len(selected) - worker_rank + 1
    launches = 0

    def sample(worker: Calibration, raw_ms: int, rep: int) -> Fraction | None:
        nonlocal launches
        request = RunRequest(worker.slot, rep, raw_ms)
        response = launch(request)
        launches += 1
        cpu = completed_cpu_ns(request, response, worker.scale)
        # A verified timeout is above the cutoff but has no completion time.
        return cpu if cpu is not None and cpu <= limit_ns else None

    if report_time:
        worker_medians = []
        over_limit = 0
        for worker, raw_ms in zip(selected, limits):
            first_two = (sample(worker, raw_ms, rep) for rep in range(2))
            within = [cpu for cpu in first_two if cpu is not None]
            if within:
                third = sample(worker, raw_ms, 2)
                if third is not None:
                    within.append(third)
            if len(within) >= 2:
                # Missing or over-limit samples sort after all of these times.
                worker_medians.append(sorted(within)[1])
            else:
                over_limit += 1
                if over_limit == failures_needed:
                    return TimingDecision(False, launches)
        return TimingDecision(True, launches, sorted(worker_medians)[worker_rank - 1])

    def worker_vote(worker: Calibration, raw_ms: int) -> bool:
        return _threshold((sample(worker, raw_ms, rep) is not None for rep in range(3)), 2, 2)

    votes = (worker_vote(worker, raw_ms) for worker, raw_ms in zip(selected, limits))
    within_limit = _threshold(votes, worker_rank, failures_needed)
    return TimingDecision(within_limit, launches)
