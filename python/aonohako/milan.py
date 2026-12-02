"""Judge an ordinary submission on the first authenticated, pinned Milan worker."""
from collections.abc import Mapping, Sequence
from copy import deepcopy
from fractions import Fraction
from math import ceil
from typing import Protocol

from .fleet import FleetUnavailable, FleetVerdict, InstanceChanged
from .threshold_vote import (MAX_RAW_LIMIT_MS, BoundResult, RunRequest, completed_cpu_ns,
                             completed_output)

PROFILE = "milan-7b13-pinned-v1"
SCALE = Fraction(183855269, 261566250)


class MilanWorker(Protocol):
    def clock_identity(self) -> tuple[str, str | None]: ...

    def execute(self, expected_instance: str, submission: Mapping, raw_limit_ms: int) -> Mapping: ...


def judge_milan(workers: Sequence[MilanWorker], submission: Mapping, limit_ms: int, *,
                max_restarts: int = 2) -> FleetVerdict:
    """Measure three fresh native executions from one worker boot with a single fixed scale."""
    if type(limit_ms) is not int or limit_ms <= 0 or ceil(limit_ms / SCALE) > MAX_RAW_LIMIT_MS:
        raise ValueError("common limit is outside the supported native CPU range")
    if type(max_restarts) is not int or max_restarts < 0:
        raise ValueError("max_restarts must be a nonnegative integer")
    raw_ms = ceil(limit_ms / SCALE)
    payload = deepcopy(submission)
    # Native workers can send all stdout in log events. Keep it available to
    # compare completed outputs even when the caller suppresses display logs.
    if payload.get("emit_logs") is False:
        payload["emit_logs"] = True
    launches = 0
    for attempt in range(max_restarts + 1):
        for slot, worker in enumerate(workers):
            identity = worker.clock_identity()
            if identity[1] == PROFILE:
                if not isinstance(identity[0], str) or not identity[0]:
                    raise FleetUnavailable("matching worker has no process identity")
                break
        else:
            raise FleetUnavailable("no enrolled worker reported the pinned Milan clock profile")
        within = []
        completed = None
        try:
            for repetition in range(3):
                request = RunRequest(slot, repetition, raw_ms)
                result = worker.execute(identity[0], payload, raw_ms)
                launches += 1
                if worker.clock_identity() != identity:
                    raise InstanceChanged("Milan worker identity or clock profile changed")
                receipt = BoundResult(request, result)
                measured = completed_cpu_ns(request, receipt, SCALE)
                completed = completed_output(receipt, completed)
                if measured is not None and measured <= limit_ms * 1_000_000:
                    within.append(measured)
        except InstanceChanged as error:
            if attempt == max_restarts:
                raise FleetUnavailable("pinned Milan worker kept changing") from error
            continue
        if len(within) < 2:
            return FleetVerdict("Time Limit Exceeded", False, launches, attempt, (identity[0],), (SCALE,))
        # All censored or omitted measurements exceed the limit. The second
        # smallest exact completion is the median of the three native launches.
        return FleetVerdict(completed[0], True, launches, attempt, (identity[0],), (SCALE,),
                            sorted(within)[1])
    raise AssertionError("unreachable restart state")
