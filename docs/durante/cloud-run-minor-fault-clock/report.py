"""Recompute the registered minor-fault comparison from the page-cohort journals."""
import argparse
import json
from pathlib import Path
import sys

from compare import compare

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "cloud-run-page-clock"))
import replay


def evaluate():
    evidence = replay.HERE / "evidence"
    # Reuse the parent's checks for the full archives, fixed schedules, admission,
    # worker identities and hashes, reference-machine audit, and deletions.
    qualification = replay.evaluate(evidence)
    if not qualification["complete"]:
        missing = [key for key, host in qualification["hosts"].items() if not host["policy_supported"]]
        return {"complete": False, "unavailable_placements": missing}

    reg = replay.read(replay.HERE / "registration.json")
    fixed = replay.export_reference(replay.ORIGINAL)
    controls = reg["controls"]
    control_reference = dict(zip(fixed["control_keys"], fixed["reference"], strict=True))
    targets = [c["case"] for c in reg["targets"]]
    cases = {c["case"]: c for c in reg["control_cases"] + reg["targets"]}
    _, gce, _ = replay.observations(evidence / "gce", "gce", reg, cases)
    target_reference = {key: replay.times(gce, "default", key) for key in targets}
    workers = []
    for slot in range(5):
        host = f"h{slot}"
        _, samples, _ = replay.observations(evidence / host, host, reg, cases)
        workers.append({k: samples["default", k] for k in cases})
    methods = compare(controls, targets, control_reference, target_reference, workers)
    return dict(complete=all("unavailable_worker" not in method for method in methods.values()),
                control_reference_journal_sha256=fixed["source"]["journal_sha256"],
                target_policy="default", methods=methods)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    text = json.dumps(evaluate(), indent=2, sort_keys=True, allow_nan=False) + "\n"
    result = HERE / "results.json"
    if args.write:
        result.write_text(text)
    elif result.read_text() != text:
        raise SystemExit("minor-fault results differ from the checked native receipts")
    else:
        print("Verified registered minor-fault comparison.")
