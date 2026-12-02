"""Common completed CPU price using sampled anonymous resident memory on all five workers."""

from fractions import Fraction
from statistics import median

WEIGHTS = (278387, 488822, 232424)
OFFSET_NS = 581027


def memory_observation(audit):
    raw = audit["wait_target_ns"]
    rss = audit["wait_max_rss_kb"]
    anon = audit.get("sampled_anon_rss_peak_kb", 0)
    if any(type(x) is not int or x < 0 for x in (raw, rss, anon)) or raw == 0:
        raise ValueError("invalid target CPU or peak memory receipt")
    if rss == 0:
        if anon:
            raise ValueError("sampled anonymous memory without peak RSS")
        return Fraction(0)
    return raw * Fraction(min(anon, rss), rss)


def estimate(adjusted_by_slot, memory_by_slot):
    if len(adjusted_by_slot) != 5 or len(memory_by_slot) != 5:
        raise ValueError("expected five workers")
    if any(len(g) != 3 for g in (*adjusted_by_slot, *memory_by_slot)):
        raise ValueError("expected three attempts per worker")
    second, third = sorted(median(g) for g in adjusted_by_slot)[1:3]
    mem = sorted(median(g) for g in memory_by_slot)[1]
    return sum(Fraction(w) * t for w, t in zip(WEIGHTS, (second, third, mem), strict=True)) / 1_000_000 + OFFSET_NS
