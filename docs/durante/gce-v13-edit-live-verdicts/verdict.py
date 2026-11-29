"""Select a completed stdout verdict, a work-clock timeout, or a fresh native run."""
from fractions import Fraction

AC = "Accepted"
WA = "Wrong Answer"
TLE = "Time Limit Exceeded"


def route(receipt, upper_price, limit_ms):
    execution = receipt["work_measurement_execution"]
    status, source = receipt["status"], execution["termination_source"]
    if status == TLE and source in ("durante_work_clock", "durante_work_clock_final"):
        return "timed_out"
    if status not in (AC, WA) or source != "stdout" or execution["state"] != "complete":
        raise ValueError("unexpected work-clock verdict: " + str(status))
    report = receipt["work_measurement"]
    if not report["complete"] or execution["output_matches"] is not (status == AC):
        raise ValueError("work count or stdout comparison unavailable")
    work = report["instructions"] + report["rep_bytes"]
    if work * Fraction(upper_price) > limit_ms * 1_000_000:
        return "fallback"
    return "accepted" if status == AC else "wrong_answer"
