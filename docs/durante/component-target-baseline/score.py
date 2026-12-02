"""An identical multiplicative price for every completed program on the fleet."""
from fractions import Fraction
from statistics import median


PAGE_NS = Fraction(13_852_773, 9_344)
TRAIN = frozenset(("contest-bfs_grid", "contest-lcs", "euler-trail-extended", "subset-sum-extended"))
METHODS = ("whole", "target", "whole_scaled", "target_scaled")


def estimate(audit, rates, *, target):
    user, system = audit["wait_user_ns"], audit["wait_system_ns"]
    pre_user = audit["rusage_baseline_user_ns"]
    pre_system = audit["rusage_baseline_system_ns"]
    if not (0 <= pre_user <= user and 0 <= pre_system <= system
            and pre_user + pre_system == audit["rusage_baseline_ns"]
            and user + system - pre_user - pre_system == audit["wait_target_ns"]):
        raise ValueError("inconsistent target CPU receipt")
    if target:
        user -= pre_user
        system -= pre_system
    pages = min(audit["wait_minor_faults"], Fraction(audit["wait_max_rss_kb"], 4))
    return rates["user_ns"] * user + max(0, rates["system_ns"] * system - PAGE_NS * pages)


def fleet(runs, rates, *, target):
    if set(runs) != set(range(5)) or set(rates) != set(runs) or any(len(v) != 3 for v in runs.values()):
        raise ValueError("expected three launches on each of five workers")
    return sorted(median(estimate(row, rates[slot], target=target) for row in group)
                  for slot, group in runs.items())[1]


def scale(estimates, reference):
    """Minimize maximum absolute relative error for the specified training pairs."""
    if not estimates or set(estimates) != set(reference):
        raise ValueError("mismatched training observations")
    ratios = [Fraction(value, reference[case]) for case, value in estimates.items()]
    if min(ratios) <= 0:
        raise ValueError("training ratios must be positive")
    return 2 / (min(ratios) + max(ratios))


def training_case(case):
    return case.split("-", 1)[1] in TRAIN
