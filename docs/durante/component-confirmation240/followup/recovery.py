"""Recover rate-limited requests only as post-measurement ordinary diagnostics."""

import gzip
import json
from time import monotonic_ns, sleep
from urllib.error import HTTPError

from pace import (
    NANOSECONDS_PER_SECOND as SECOND, REQUESTS_PER_MINUTE, START_INTERVAL_NS, rate_limit_metadata,
)


MAX_PAIRS = 20
MAX_ATTEMPTS = 2
MAX_WAIT_NS = 15 * SECOND
TOTAL_BUDGET_NS = 120 * SECOND
ATTEMPT_TIMEOUT_S = 15

TRANSPORT_POLICY = {
    "requests_per_worker_per_minute": REQUESTS_PER_MINUTE,
    "minimum_start_interval_ns": START_INTERVAL_NS,
    "primary_wire_attempts_per_launch": 1,
    "recovery": {
        "scope": "separate_post_measurement_ordinary_diagnostics",
        "max_case_slot_pairs": MAX_PAIRS,
        "max_wire_attempts_per_pair": MAX_ATTEMPTS,
        "max_sleep_ns": MAX_WAIT_NS,
        "schedule_budget_ns": TOTAL_BUDGET_NS,
        "socket_timeout_seconds": ATTEMPT_TIMEOUT_S,
    },
}


def candidates(receipts):
    """Choose at most one actual HTTP 429 observation for each case and slot."""
    first = {}
    for row in receipts:
        if row["path"] == "/execute" and row.get("http_status") == 429:
            first.setdefault((row["phase"], row["slot"]), row)
    # Prefer the first ordinary comparator's slot, then order by observed receipt.
    return sorted(first.values(), key=lambda r: (r["slot"] != 0, r["ordinal"]))


def wait_budget(last, now, deadline, attempt):
    """Return a safe wait, or the reason the registered retry will be skipped."""
    source_delay = last.get("retry_after_ns")
    delay = source_delay if source_delay is not None else (2 ** (attempt - 1)) * SECOND
    elapsed = max(0, now - last["rate_limit_received_ns"])
    remaining = max(0, delay - elapsed)
    if remaining > MAX_WAIT_NS:
        return None, "retry_after_exceeds_wait_budget"
    if now + remaining >= deadline:
        return None, "retry_deadline"
    return remaining, None


class DiagnosticOpener:
    """Track the moment the paced request begins and metadata of a possible 429."""

    def __init__(self, paced, deadline, now):
        self.paced = paced
        self.deadline = deadline
        self.now = now
        self.started = False
        self.metadata = {}

    def open(self, request, *, timeout):
        try:
            return self.paced.open(request, timeout=min(timeout, ATTEMPT_TIMEOUT_S),
                                   on_start=self.mark_started, deadline_ns=self.deadline)
        except HTTPError as error:
            if error.code == 429:
                self.metadata = rate_limit_metadata(error, now=self.now)
            raise

    def mark_started(self, _):
        self.started = True


def retry(candidate, *, run_one, write, deadline, now=monotonic_ns, wait=sleep):
    """Write an individual row for every attempted request or budget rejection."""
    last = candidate
    for attempt in range(1, MAX_ATTEMPTS + 1):
        wait_ns, reason = wait_budget(last, now(), deadline, attempt)
        identity = dict(case_id=candidate["phase"], slot=candidate["slot"],
                        request_sha256=candidate["request_sha256"],
                        primary_ordinal=candidate["ordinal"], attempt=attempt)
        if reason:
            write(dict(identity, wire_attempt=False, skipped=reason))
            break
        next_start = now() + wait_ns
        while now() < next_start < deadline:
            wait(max(0, next_start - now()) / SECOND)
        if now() >= deadline or next_start >= deadline:
            write(dict(identity, wire_attempt=False, skipped="retry_deadline"))
            break
        receipt = run_one(attempt)
        assert all(receipt[k] == identity[k] for k in ("case_id", "slot", "request_sha256"))
        write(dict(receipt, primary_ordinal=identity["primary_ordinal"], attempt=attempt))
        if not receipt["wire_attempt"] or receipt.get("http_status") != 429:
            break
        last = receipt


def recover_rejected(workers, cases, openers):
    from common import D, DATA, h, wire
    from supplemental import load_body, one

    mapping = {row["case_id"]: row for row in cases}
    deadline = monotonic_ns() + TOTAL_BUDGET_NS
    with gzip.open(D / "http.jsonl.gz", "rt") as primary:
        selected = candidates(json.loads(line) for line in primary)
    with gzip.open(D / "rate-limit-diagnostic-http.jsonl.gz", "xb", compresslevel=5) as journal:
        ordinal = 0

        def write(row):
            journal.write(wire(row) + b"\n")
            journal.flush()

        for candidate in selected:
            name, slot = candidate["phase"], candidate["slot"]
            if ordinal == MAX_PAIRS:
                write(dict(case_id=name, slot=slot, request_sha256=candidate["request_sha256"],
                           primary_ordinal=candidate["ordinal"], wire_attempt=False, skipped="pair_limit"))
                continue
            ordinal += 1
            case = mapping[name]
            raw = load_body(DATA, case)
            assert h(raw) == candidate["request_sha256"]
            worker, meta = workers[slot]

            def run_one(attempt):
                opener = DiagnosticOpener(openers[slot], deadline, monotonic_ns)
                row = one(worker, meta, opener, case, raw, (ordinal - 1) * MAX_ATTEMPTS + attempt)
                return dict(row, wire_attempt=opener.started, **opener.metadata)

            retry(candidate, run_one=run_one, write=write, deadline=deadline)
