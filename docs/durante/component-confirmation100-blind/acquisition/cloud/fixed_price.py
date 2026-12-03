"""A single price for completed executions, including a measured VM startup contribution."""

from fractions import Fraction
from statistics import median

WEIGHTS = (470385, 337356, 97334)
INTERCEPT_NS = 415278
# Median of the ordinary CPU1 medians for each runtime's two short generic controls.
REFERENCE_NS = {"beam": 169562000, "jvm": 32903500, "js": 22935000, "pypy": 30568000}
RUNTIME = {"ERLANG": "beam", "JAVA21": "jvm", "JAVASCRIPT": "js", "PYPY3": "pypy",
           "CPP20": None, "RUST2024": None}


def observed_boot(probes_by_slot, runtime):
    if set(probes_by_slot) != set(range(5)):
        raise ValueError("expected the five enrolled processes")
    costs = []
    for probes in probes_by_slot.values():
        pair = []
        for task in ("walk", "rank"):
            samples = probes[f"{runtime}-{task}-short"]
            if len(samples) != 3 or any(type(s) is not int or s <= 0 for s in samples):
                raise ValueError("expected three positive CPU times for each short control")
            pair.append(Fraction(median(samples)))
        costs.append(median(pair))
    return sorted(costs)[1]


def price(raw2, adjusted2, adjusted3, memory2, language, boot_ns):
    if raw2 <= 0 or min(adjusted2, adjusted3, memory2) < 0:
        raise ValueError("invalid completed time")
    base = sum(Fraction(w) * t for w, t in zip(WEIGHTS, (adjusted2, adjusted3, memory2), strict=True)) / 1000000 + INTERCEPT_NS
    runtime = RUNTIME[language]
    if runtime is None:
        if boot_ns is not None:
            raise ValueError("unexpected VM boot control for a native process")
        return base
    if boot_ns is None or boot_ns <= 0:
        raise ValueError("missing VM boot control")
    share = min(1, Fraction(boot_ns, raw2))
    reference = min(1, Fraction(raw2, boot_ns)) * REFERENCE_NS[runtime]
    return (1 - Fraction(1, 2) * share) * base + Fraction(1, 2) * reference
