"""Compare two common fleet ranks across every five-worker placement in three cohorts."""
import argparse
from collections import Counter
from fractions import Fraction
from itertools import combinations
import json
from statistics import median

from export_reference import export_reference
from fleet_score import HERE, PREVIOUS, calibrate, read_collections
from historical import historical_inputs
from replacements import fleets


def groups():
    original, *replacements = (slots for _, _, slots in fleets(5))
    return {"original": [original], "single_replacement": replacements,
            "all_five_of_twelve": list(combinations(range(12), 5))}


def score(values, reference, placements, rank):
    """Report each placement against the held-out GCE medians with an inclusive bound."""
    low = high = None
    misses = Counter()
    all_pass = 0
    for slots in placements:
        passed = True
        for key, workers in values.items():
            estimate = sorted(workers[slot] for slot in slots)[rank - 1]
            error = estimate / reference[key] - 1
            if abs(error) > Fraction(3, 10):
                misses[key] += 1
                passed = False
            if low is None or error < low[0]:
                low = (error, key, slots, estimate)
            if high is None or error > high[0]:
                high = (error, key, slots, estimate)
        all_pass += passed

    def witness(row):
        error, key, slots, estimate = row
        return dict(case=key, fleet=sorted(slots), reference_ns=reference[key],
                    estimate_ns=estimate.as_integer_ratio(), signed_error=float(error))

    total = len(placements) * len(values)
    return dict(within_30=total - sum(misses.values()), comparisons=total, fleets_all_pass=all_pass,
                fleets=len(placements), misses_by_case=dict(misses), lowest=witness(low), highest=witness(high))


def compare(values, truth):
    return {group: {str(rank): score(values, truth, slots, rank) for rank in (2, 3)}
            for group, slots in groups().items()}


def evaluate():
    frozen = export_reference(PREVIOUS)
    _, controls, holdouts, local, scales, truth = historical_inputs(HERE.parent, 12)
    if controls != frozen["control_keys"]:
        raise ValueError("historical controls differ from the fixed Milan panel")
    observed = {k: [s * w[k] for s, w in zip(scales, local, strict=True)] for k in holdouts}
    cohorts = {"246": compare(observed, truth)}
    first, second, _ = read_collections(HERE / "evidence")
    for name, (reg, reference, workers) in zip(("247", "249"), (first, second), strict=True):
        if reg["control_keys"] != frozen["control_keys"]:
            raise ValueError("new enrollment controls differ from the fixed Milan panel")
        profiles = calibrate(frozen["reference"], [[w[k] for k in controls] for w in workers], selection="enrolled")
        observed = {k: [p.scale * median(workers[p.slot][k]) for p in profiles] for k in reg["holdout_keys"]}
        cohorts[name] = compare(observed, {k: median(reference[k]) for k in observed})
    return dict(reference_sha256=frozen["source"]["receipt_sha256"], cohorts=cohorts)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--write", action="store_true")
    args = cli.parse_args()
    result = json.dumps(evaluate(), sort_keys=True, indent=2, allow_nan=False) + "\n"
    path = HERE / "rank-transfer-results.json"
    if args.write:
        path.write_text(result)
    elif result != path.read_text():
        raise SystemExit("published worker-rank results differ from the raw journals")
    print("Verified both ranks across all five-worker fleets in three Cloud Run enrollments.")
