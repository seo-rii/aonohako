"""A single time price based on observed target CPU and user share for all six languages."""

from fractions import Fraction
from statistics import median


TRANSITION_NS = 250_000_000


def price(startup_estimate, raw_second, slots, rates):
    """Blend the existing startup estimate with sustained user CPU on user-heavy targets."""
    if set(slots) != set(rates) or set(slots) != set(range(5)) or raw_second <= 0:
        raise ValueError("expected all five completed workers")
    user_times, calibrated = [], []
    for slot, launches in slots.items():
        if len(launches) != 3:
            raise ValueError("expected three launches per worker")
        measured = []
        for audit in launches:
            user = audit["wait_user_ns"] - audit["rusage_baseline_user_ns"]
            system = audit["wait_system_ns"] - audit["rusage_baseline_system_ns"]
            if min(user, system) < 0 or user + system != audit["wait_target_ns"]:
                raise ValueError("invalid target user/system split")
            measured.append(user)
        user_median = median(measured)
        user_times.append(user_median)
        calibrated.append(user_median * rates[slot])
    user_second = sorted(user_times)[1]
    calibrated_second = sorted(calibrated)[1]
    share = Fraction(user_second, raw_second)
    user_weight = min(1, max(0, (share - Fraction(1, 2)) * 5))
    duration_weight = Fraction(raw_second ** 2, raw_second ** 2 + TRANSITION_NS ** 2)
    return startup_estimate + user_weight * duration_weight * (calibrated_second - startup_estimate)
