"""Check global scale feasibility, GCE spread and probe-only spare selection."""
import argparse
from fractions import Fraction
from itertools import combinations
import json
from statistics import median

from export_reference import export_reference
from fleet_score import HERE, PREVIOUS, calibrate, read_collections
from replacements import fleets

TOLERANCE = Fraction(3, 10)


def scale_bounds(low, high):
    """Interval of multipliers meeting the target, and minimax absolute error."""
    return ((1 - TOLERANCE) / low, (1 + TOLERANCE) / high, (high - low) / (high + low))


def misses_every_sample(estimate, samples):
    return all(abs(estimate / sample - 1) > TOLERANCE for sample in samples)


def probe_distance(initial, candidate):
    """Largest symmetric relative change of the fleet median across the 24 probes."""
    return max(max(old / new, new / old) for old, new in zip(initial, candidate, strict=True))


def report_bound(low, high):
    lower, upper, best_error = scale_bounds(low[0], high[0])
    return dict(required_minimum=lower.as_integer_ratio(), allowed_maximum=upper.as_integer_ratio(),
                feasible=lower <= upper, best_possible_max_error=float(best_error),
                low_witness=low[1], high_witness=high[1])


def witness(study, case, removed, added, estimate, trials):
    return dict(study=study, case=case, removed=removed, added=added, estimate_ns=estimate.as_integer_ratio(),
                gce_trials_ns=trials, error_vs_median=float(estimate / median(trials) - 1),
                error_vs_fastest=float(estimate / min(trials) - 1), error_vs_slowest=float(estimate / max(trials) - 1))


def analyze(study, reg, truth, workers, fixed):
    controls, targets = reg["control_keys"], reg["holdout_keys"]
    if controls != fixed["control_keys"] or set(controls) & set(targets):
        raise ValueError("unexpected controls or held-out targets")
    profiles = calibrate(fixed["reference"], [[w[k] for k in controls] for w in workers], selection="enrolled")
    times = [{k: p.scale * median(workers[p.slot][k]) for k in controls + targets} for p in profiles]
    original = [median(times[i][k] for i in range(5)) for k in controls]
    distances, grades = {}, {}
    low = high = None
    persistent = {}
    for removed, added, ids in fleets(5):
        if removed is None:
            continue
        new = [median(times[i][k] for i in ids) for k in controls]
        distances[removed, added] = probe_distance(original, new)
        passes = 0
        for k in targets:
            estimate = median(times[i][k] for i in ids)
            samples = truth[k]
            ratio = estimate / median(samples)
            passes += abs(ratio - 1) <= TOLERANCE
            if misses_every_sample(estimate, samples):
                persistent[k] = persistent.get(k, 0) + 1
            if low is None or ratio < low[0]:
                low = ratio, witness(study, k, removed, added, estimate, samples)
            if high is None or ratio > high[0]:
                high = ratio, witness(study, k, removed, added, estimate, samples)
        grades[removed, added] = passes

    selection = {}
    for count in (2, 7):
        all_pass = within = options = 0
        for removed in range(5):
            for candidates in combinations(range(5, 12), count):
                # Enrollment order breaks equal probe-distance ties.
                choice = min(candidates, key=lambda i: (distances[removed, i], i))
                score = grades[removed, choice]
                all_pass += score == len(targets)
                within += score
                options += 1
        selection[str(count)] = dict(options=options, fleets_all_pass=all_pass, comparisons=options * len(targets),
                                     within_30=within)
    return (dict(targets=len(targets), scalar=report_bound(low, high), outside_all_seven_gce_times=persistent,
                 spare_choices=selection), low, high)


def evaluate():
    fixed = export_reference(PREVIOUS)
    first, second, _ = read_collections(HERE / "evidence")
    rows, lows, highs = {}, [], []
    for study, (reg, truth, workers) in zip(("247", "249"), (first, second), strict=True):
        rows[study], low, high = analyze(study, reg, truth, workers, fixed)
        lows.append(low)
        highs.append(high)
    return dict(reference_sha256=fixed["source"]["receipt_sha256"], cohorts=rows,
                pooled_scalar=report_bound(min(lows, key=lambda r: r[0]), max(highs, key=lambda r: r[0])))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--write", action="store_true")
    args = cli.parse_args()
    result = json.dumps(evaluate(), indent=2, sort_keys=True, allow_nan=False) + "\n"
    dest = HERE / "replacement-bounds.json"
    if args.write:
        dest.write_text(result)
    elif result != dest.read_text():
        raise SystemExit("clock replacement bounds differ from the published replay")
    print("Verified the scale bounds, native GCE spread and probe-only spare selection.")
