"""Evaluate prespecified fleet choices using only a fixed boot-probe calibration."""
import argparse
from fractions import Fraction
from itertools import combinations
import json
from pathlib import Path
from statistics import median
import sys

HERE = Path(__file__).resolve().parent
PREVIOUS = HERE.parent / "cloud-run-global-probes"
sys.path.append(str(PREVIOUS))

from clock_model import calibrate
from evaluate import file_digest, prices, read_all, read_workers

FREEZE = "67d265f89f4eb8cb4e9db8bfdf5ac7b8f2834b60"
REGISTRATION = "ea69620e55454fde11f5d80419d898d0fb3150046e10036330b4d0ed6e3fca9e"


def choose_joint(probes, reference):
    """Minimize worst probe error, breaking ties by tuple of enrollment slots."""
    best, best_slots, tied = None, (), 0
    for slots in combinations(range(len(probes)), 5):
        worst = max(
            abs(median(probes[i][k] for i in slots) / truth - 1)
            for k, truth in enumerate(reference)
        )
        if best is None or worst < best:
            best, best_slots, tied = worst, slots, 1
        elif worst == best:
            tied += 1
    return best_slots, best, tied


def forecast(reg, workers, probe_reference):
    controls = reg["control_keys"]
    reference = [probe_reference[k] for k in controls]
    profiles = calibrate(reference, [[w[k] for k in controls] for w in workers])
    scales = {w.slot: w.scale for w in profiles}
    scaled = [
        [scales[i] * median(w[k]) for k in controls]
        for i, w in enumerate(workers)
    ]
    joint, worst, ties = choose_joint(scaled, list(map(median, reference)))
    fleets = dict(first5=tuple(range(5)), individual5=tuple(w.slot for w in profiles[:5]),
                  joint5=joint, all12=tuple(range(12)))
    estimates = {}
    for name, slots in fleets.items():
        estimates[name] = {
            k: median(scales[i] * median(workers[i][k]) for i in slots)
            for k in reg["holdout_keys"]
        }
    return dict(fleets=fleets, estimates=estimates, joint_probe_error=float(worst),
                joint_ties=ties, scales={i: s.as_integer_ratio() for i, s in scales.items()})


def summarize(cases):
    worst = max(cases, key=lambda k: abs(cases[k]["relative_error"]))
    return dict(total=len(cases), within_30=sum(d["within_30"] for d in cases.values()),
                median_absolute_error=median(abs(d["relative_error"]) for d in cases.values()),
                worst_case=worst, worst_signed_error=cases[worst]["relative_error"])


def compare(prediction, reference, languages):
    reports = {}
    for policy, estimates in prediction["estimates"].items():
        rows = {}
        for k, price in estimates.items():
            truth = median(reference[k])
            error = (price - truth) / truth
            rows[k] = dict(exact_ns=price.as_integer_ratio(), reference_ns=truth,
                           relative_error=float(error), within_30=abs(error) <= Fraction(3, 10))
        by_language = {
            lang: summarize({k: row for k, row in rows.items() if languages[k] == lang})
            for lang in sorted(set(languages.values()))
        }
        reports[policy] = dict(cases=rows, overall=summarize(rows), by_language=by_language)
    metadata = {k: v for k, v in prediction.items() if k != "estimates"}
    return dict(policies=reports, **metadata)


def read_collections(root):
    """Load both receipted collections and verify independence of targets and placements."""
    if file_digest(HERE / "registration.json") != REGISTRATION:
        raise ValueError("changed registration")
    reg = json.loads((HERE / "registration.json").read_bytes())
    old_root = PREVIOUS / "evidence"
    old, previous_ref, previous_workers, _ = read_all(old_root)
    cases = {c["case"]: c for c in reg["cases"]}
    prior = {c["case"]: c for c in old["cases"]}
    controls, targets = reg["control_keys"], reg["holdout_keys"]
    if (controls != old["control_keys"] or any(cases[k] != prior[k] for k in controls)
            or len(cases) != 72 or len(set(targets)) != 48 or set(targets) & set(controls)
            or {cases[k]["input_sha256"] for k in targets} & {r["input_sha256"] for r in old["cases"]}):
        raise ValueError("changed controls or missing independent targets")

    _, ref, workers, ids = read_workers(root, reg, FREEZE, REGISTRATION, HERE / "guest.py")
    expected_hash = file_digest(PREVIOUS / "guest.py")
    ref_id = json.loads((root / "gce/identity.json").read_bytes())
    if any(i["probe_guest_sha256"] != expected_hash for i in [ref_id, *ids]):
        raise ValueError("changed parent clock guest")
    previous_ids = {
        json.loads(p.read_bytes())["instance_uuid"] for p in old_root.glob("*/identity.json")
    }
    if any(i["instance_uuid"] in previous_ids for i in [ref_id, *ids]):
        raise ValueError("reused previous placement")

    return (old, previous_ref, previous_workers), (reg, ref, workers), ids


def evaluate(root):
    (old, previous_ref, previous_workers), (reg, ref, workers), ids = read_collections(root)
    languages = {c["case"]: c["language"] for c in reg["cases"] if c["case"] in reg["holdout_keys"]}
    fresh = compare(forecast(reg, workers, ref), ref, languages)
    persistent = compare(forecast(reg, workers, previous_ref), ref, languages)
    previous = prices(old, previous_ref, previous_workers)["policies"]["first5"]["cases"]
    combined = dict(previous)
    combined.update(persistent["policies"]["first5"]["cases"])
    if len(combined) != 84:
        raise ValueError("overlapping holdouts across the two studies")
    return dict(primary_passed=fresh["policies"]["first5"]["overall"]["within_30"] == 48,
                fresh=fresh, persistent=persistent, fixed_reference_first5=summarize(combined),
                placements=[i["cpu_model"] for i in ids])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--evidence", type=Path, default=HERE / "evidence")
    cli.add_argument("--write", action="store_true")
    args = cli.parse_args()
    text = json.dumps(evaluate(args.evidence), indent=2, sort_keys=True) + "\n"
    if args.write:
        (HERE / "results.json").write_text(text)
    elif (HERE / "results.json").read_text() != text:
        raise SystemExit("different recorded scores")
    print("Verified enrollment, calibration, held-out prices and removal.")
