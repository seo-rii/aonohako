"""Replay the reference-reuse experiment and the registered deadline sensitivity checks."""
import argparse
from fractions import Fraction
import gzip
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import subprocess
import sys

from clock_model import calibrate, estimate

HERE = Path(__file__).resolve().parent
PREVIOUS = HERE.parent / "cloud-run-managed-clock"
PERCENTS = (70, 95, 105, 130)
MILLISECOND = 1_000_000


def previous_reference(registration, fresh_identity):
    # This is the original study verifier, with its own module search path.
    subprocess.run([sys.executable, "-B", str(PREVIOUS / "score.py")], check=True, stdout=subprocess.DEVNULL)
    original = json.loads((PREVIOUS / "registration.json").read_bytes())
    if any(original[k] != registration[k] for k in ("image", "runtime_bundle_sha256")):
        raise ValueError("old reference has a different runtime image or bundle")
    old_cases = {r["case"]: r for r in original["cases"]}
    controls = {case: [] for case in registration["control_keys"]}
    for row in registration["cases"]:
        key = row["case"]
        if key in controls and any(row[k] != old_cases[key][k] for k in ("program_sha256", "input_sha256", "stdout_sha256")):
            raise ValueError(f"reference probe changed across studies: {key}")
    directory = PREVIOUS / "evidence/gce"
    ident = json.loads((directory / "identity.json").read_bytes())
    if (ident["instance_uuid"] == fresh_identity["instance_uuid"] or ident["revision"] == fresh_identity["revision"]
            or any(ident[k] != fresh_identity[k] for k in ("cpu_model", "affinity", "runtime_sha256", "runtime_versions"))):
        raise ValueError("expected identical runtime bytes and CPU profile on a different pinned GCE boot")
    raw = gzip.decompress((directory / "trials.jsonl.gz").read_bytes())
    cloud = json.loads((directory / "cloud.json").read_bytes())
    if sha256(raw).hexdigest() != cloud["journal_sha256"]:
        raise ValueError("old GCE journal digest differs")
    for line in raw.splitlines():
        row = json.loads(line)
        if row["case"] in controls:
            controls[row["case"]].append(row["cpu_ns"])
    if any(len(samples) != 7 for samples in controls.values()):
        raise ValueError("incomplete old reference probe")
    return controls


def profile(controls, reference, workers):
    return calibrate([reference[k] for k in controls],
                     [[worker[k] for k in controls] for worker in workers])


def deadline_table(rows, ranked, workers):
    counts = {}
    for pct in PERCENTS:
        false_completion, false_timeout = [], []
        rounded_changes = {"floor_ms": [], "ceil_ms": []}
        for row in rows:
            case, native = row["case"], row["reference_ns"]
            time = Fraction(*row["exact_ns"])
            limit = Fraction(pct * native, 100)
            expected, predicted = native <= limit, time <= limit
            if expected and not predicted:
                false_timeout.append(case)
            if predicted and not expected:
                false_completion.append(case)
            votes = {"exact": 0, "floor_ms": 0, "ceil_ms": 0}
            for host in ranked[:5]:
                raw_limit = limit / host.scale
                floor_ms = raw_limit // MILLISECOND
                ceil_ms = -(-raw_limit // MILLISECOND)
                bounds = {"exact": raw_limit, "floor_ms": floor_ms * MILLISECOND, "ceil_ms": ceil_ms * MILLISECOND}
                for label, threshold in bounds.items():
                    votes[label] += sum(t <= threshold for t in workers[host.slot][case]) >= 2
            if (votes["exact"] >= 3) != predicted:
                raise ValueError("two-level majority differs from exact five-host estimate")
            for direction, diffs in rounded_changes.items():
                if (votes[direction] >= 3) != predicted:
                    diffs.append(case)
        counts[str(pct)] = dict(compared=len(rows), false_completion=false_completion, false_timeout=false_timeout,
                                disputes=len(false_completion) + len(false_timeout),
                                exploratory_changes_from_rounding_worker_limit=rounded_changes)
    return counts


def replay(root):
    from evaluate import read_all

    reg, native, workers, _ = read_all(root)
    fresh_identity = json.loads((root / "gce/identity.json").read_bytes())
    historical = previous_reference(reg, fresh_identity)
    controls, targets = reg["control_keys"], reg["holdout_keys"]
    drift = {k: float(Fraction(median(native[k]), median(historical[k])) - 1) for k in controls}
    result = {"prior_probe_drift": drift, "reference_profiles": {}}
    for label, reference in (("fresh", native), ("persistent", historical)):
        ranked = profile(controls, reference, workers)
        selected = ranked[:5]
        rows = []
        for case in targets:
            batches = {host.slot: workers[host.slot][case] for host in selected}
            time = estimate(ranked, batches)
            target = median(native[case])
            error = time / target - 1
            rows.append(dict(case=case, exact_ns=list(time.as_integer_ratio()), reference_ns=target,
                             relative_error=float(error), within_30=(abs(error) <= Fraction(3, 10))))
        result["reference_profiles"][label] = dict(ranked_slots=[w.slot for w in ranked],
            selected_profiles=[dict(slot=w.slot, scale=list(w.scale.as_integer_ratio())) for w in selected],
            comparisons=len(rows), within_30=sum(r["within_30"] for r in rows),
            median_absolute_error=median(abs(r["relative_error"]) for r in rows),
            worst=max(rows, key=lambda r: abs(r["relative_error"])), cases=rows,
            deadline_percent_of_reference=deadline_table(rows, ranked, workers))
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--evidence", type=Path, default=HERE / "evidence")
    cli.add_argument("--write", action="store_true")
    args = cli.parse_args()
    encoded = json.dumps(replay(args.evidence), sort_keys=True, indent=2) + "\n"
    report = HERE / "transfer-results.json"
    if args.write:
        report.write_text(encoded)
    elif encoded != report.read_text():
        raise SystemExit("calibration reference transfer results differ")
    print("Verified both pinned references, common clock prices and cutoff comparisons.")
