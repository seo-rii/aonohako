"""A five-worker native judging clock calibrated for the lifetime of each worker process."""
from collections.abc import Mapping, Sequence
from copy import deepcopy
from dataclasses import dataclass
from fractions import Fraction
from threading import Lock
from typing import Any, Protocol

from .clock_model import Calibration, calibrate_slot, reference_medians
from .threshold_vote import BoundResult, RunRequest, TimingUnavailable, decide


class InstanceChanged(RuntimeError):
    """The worker that received the request is no longer the enrolled process."""


class FleetUnavailable(RuntimeError):
    """A stable five-worker fleet could not produce a decision."""


class Worker(Protocol):
    """Authenticated transport to one slot. All CPU measurements are in nanoseconds."""

    def identity(self) -> str: ...

    def probes(self, expected_instance: str, slot: int) -> Mapping[str, Sequence[int]]:
        """Run the guarded, registered 24-probe batch, with three trials per probe."""
        ...

    def execute(self, expected_instance: str, submission: Any, raw_limit_ms: int) -> Mapping:
        """Send the guarded submission with this native limit and verify its response binding."""
        ...


@dataclass(frozen=True)
class FleetVerdict:
    status: str
    within_limit: bool
    launches: int
    restarts: int
    instances: tuple[str, ...]
    scales: tuple[Fraction, ...]
    reference_cpu_ns: Fraction | None = None


class FleetClock:
    """Reuse one calibrated first-five fleet across submissions.

    Each transport verifies the expected process on both the request and the
    response, raising InstanceChanged on a replacement. The five slots are in
    enrollment order. One object serializes its judgments and retains only
    complete calibration batches for its current slots.
    """

    def __init__(self, reference: Mapping[str, Sequence[int]], workers: Sequence[Worker], *,
                 max_restarts: int = 2):
        if len(workers) != 5:
            raise ValueError("the enrolled clock requires exactly five worker slots")
        if type(max_restarts) is not int or max_restarts < 0:
            raise ValueError("max_restarts must be a nonnegative integer")
        if not isinstance(reference, Mapping) or any(not isinstance(k, str) or not k for k in reference):
            raise ValueError("expected fixed reference measurements keyed by probe ID")
        self._keys = tuple(reference)
        self._reference = reference_medians([reference[key] for key in self._keys])
        self._workers = tuple(workers)
        self._max_restarts = max_restarts
        self._profiles: dict[int, tuple[str, Calibration]] = {}
        self._lock = Lock()

    def _snapshot(self) -> tuple[str, ...]:
        identities = tuple(w.identity() for w in self._workers)
        if any(not isinstance(i, str) or not i for i in identities) or len(set(identities)) != 5:
            raise FleetUnavailable("five distinct worker process identities are required")
        return identities

    def _profile(self, slot: int, instance: str) -> Calibration:
        cached = self._profiles.get(slot)
        if cached is not None and cached[0] == instance:
            return cached[1]
        self._profiles.pop(slot, None)
        batch = self._workers[slot].probes(instance, slot)
        if not isinstance(batch, Mapping) or set(batch) != set(self._keys):
            raise ValueError(f"incomplete or unexpected probe IDs at slot {slot}")
        profile = calibrate_slot(slot, self._reference, [batch[k] for k in self._keys])
        self._profiles[slot] = (instance, profile)
        return profile

    def judge(self, submission: Any, limit_ms: int, *, report_time: bool = False) -> FleetVerdict:
        """Judge one immutable submission at a common CPU limit in milliseconds.

        The native stdout checker decides completed outcomes. An ordinary RE,
        MLE, wall timeout or other ineligible result raises TimingUnavailable
        with the original worker receipt. Launches counts returned native
        results, including ones discarded when the fleet changed. With
        report_time, a completed verdict includes the calibrated fleet CPU
        time as an exact fraction of a nanosecond.
        """
        if type(limit_ms) is not int or limit_ms <= 0:
            raise ValueError("limit_ms must be a positive integer")
        payload = deepcopy(submission)
        launches = 0
        with self._lock:
            for attempt in range(self._max_restarts + 1):
                try:
                    instances = self._snapshot()
                    profile = [self._profile(i, instance) for i, instance in enumerate(instances)]
                    completed = None

                    def launch(request: RunRequest) -> BoundResult:
                        nonlocal launches, completed
                        slot = request.slot
                        try:
                            result = self._workers[slot].execute(instances[slot], payload, request.raw_limit_ms)
                        except InstanceChanged:
                            self._profiles.pop(slot, None)
                            raise
                        launches += 1
                        receipt = BoundResult(request, result)
                        if isinstance(result, Mapping) and result.get("status") in ("Accepted", "Wrong Answer"):
                            # The native result omits an empty stdout. Different
                            # programs may have different checker comparison rules.
                            output = result.get("stdout", "")
                            if not isinstance(output, str) or result.get("stdout_truncated") or result.get("stderr_truncated"):
                                raise TimingUnavailable("incomplete completed native output", receipt)
                            observed = result["status"], output
                            if completed is not None and observed != completed:
                                raise TimingUnavailable("inconsistent completed native outputs", receipt)
                            completed = observed
                        return receipt

                    decision = decide(profile, limit_ms * 1_000_000, launch, selection="enrolled",
                                      report_time=report_time)
                    # A majority may have skipped a slot. Include it in the
                    # final snapshot so membership changes cannot mix epochs.
                    if self._snapshot() != instances:
                        raise InstanceChanged("fleet membership changed during the decision")
                    if decision.within_limit and completed is None:
                        raise FleetUnavailable("no completed native output for a within-limit decision")
                    status = completed[0] if decision.within_limit else "Time Limit Exceeded"
                    return FleetVerdict(status, decision.within_limit, launches, attempt, instances,
                                       tuple(p.scale for p in profile), decision.reference_cpu_ns)
                except InstanceChanged as error:
                    if attempt == self._max_restarts:
                        raise FleetUnavailable("fleet membership kept changing; no verdict issued") from error
