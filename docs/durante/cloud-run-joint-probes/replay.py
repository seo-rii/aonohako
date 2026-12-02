"""Price five workers jointly using fixed boot probes, then replay held-out submissions."""
import argparse
from fractions import Fraction
import json
from pathlib import Path
from statistics import median
import subprocess
import sys

import numpy as np
from scipy.optimize import nnls

HERE = Path(__file__).resolve().parent
PANEL = HERE.parent / "cloud-run-probe-fleets"
FRESH = HERE.parent / "cloud-run-fresh-order"
sys.path.insert(0, str(PANEL))
from fleet_score import read_collections
from replacements import fleets
from score import series

DENOMINATOR = 10**9


def fit(control_times, pinned):
    if len(control_times) != 5 or len(pinned) != 24 or any(set(w) != set(pinned) for w in control_times):
        raise ValueError("expected five complete worker profiles and 24 fixed reference probes")
    matrix = np.asarray([[w[key] / truth for w in control_times] for key, truth in pinned.items()])
    weights, _ = nnls(matrix, np.ones(len(pinned)))
    return [Fraction(round(float(w) * DENOMINATOR), DENOMINATOR) for w in weights]


def predictions(slots, workers, pinned, keys):
    profiles = [{key: workers[i][key] for key in pinned} for i in slots]
    weights = fit(profiles, pinned)
    scales = [median(Fraction(pinned[k], w[k]) for k in pinned) for w in profiles]
    estimates = {}
    for key in keys:
        samples = [workers[i][key] for i in slots]
        estimates[key] = {
            "joint": sum(a * x for a, x in zip(weights, samples, strict=True)),
            "rank2": sorted(a * x for a, x in zip(scales, samples, strict=True))[1],
        }
    return weights, estimates


def score(reg, reference, workers, pinned):
    keys = reg["holdout_keys"]
    if list(pinned) != reg["control_keys"] or set(keys) & pinned.keys():
        raise ValueError("changed probe or target assignment")
    rows = []
    for _, _, slots in fleets(5):
        if max(slots) >= len(workers):
            continue
        weights, estimates = predictions(slots, workers, pinned, keys)
        row = {"slots": slots, "weights_billionths": [int(w * DENOMINATOR) for w in weights]}
        for method in ("joint", "rank2"):
            errors = {key: estimates[key][method] / reference[key] - 1 for key in keys}
            misses = {}
            for key, error in errors.items():
                if abs(error) > Fraction(3, 10):
                    misses[key] = {"signed_error": float(error), "reference_ns": reference[key],
                                   "estimate_ns": estimates[key][method].as_integer_ratio()}
            worst = max(errors, key=lambda k: abs(errors[k]))
            row[method] = {"within_30": len(keys) - len(misses), "misses": misses,
                           "worst_case": worst, "worst_error": float(errors[worst])}
        rows.append(row)
    return {"targets": len(keys), "original": rows[0], "replacements": rows[1:]}


def medians(times):
    return {key: median(samples) for key, samples in times.items()}


def evaluate():
    old, expanded, _ = read_collections(PANEL / "evidence")
    pinned = {key: median(old[1][key]) for key in old[0]["control_keys"]}
    results = {}
    for label, (reg, reference, workers) in (("247", old), ("249", expanded)):
        results[label] = score(reg, medians(reference), [medians(w) for w in workers], pinned)

    subprocess.run([sys.executable, "-B", str(FRESH / "replay.py")], check=True, stdout=subprocess.DEVNULL)
    reg, reference, _ = expanded
    workers = [series(FRESH / "evidence" / f"h{i}", f"h{i}", reg)[1] for i in range(5)]
    results["260"] = score(reg, medians(reference), workers, pinned)
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    result = json.dumps(evaluate(), indent=2, sort_keys=True, allow_nan=False) + "\n"
    path = HERE / "results.json"
    if args.write:
        path.write_text(result)
    elif path.read_text() != result:
        raise SystemExit("joint probe results differ from the raw journals")
    print("Verified all three enrollments and both sets of worker replacements.")
