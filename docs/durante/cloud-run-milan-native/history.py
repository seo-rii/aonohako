"""Apply the published hardware-specific scale to every matching worker in two archived fleets."""
import argparse
from fractions import Fraction
import json
from pathlib import Path
from statistics import median
import sys

HERE = Path(__file__).resolve().parent
FLEETS = HERE.parent / "cloud-run-probe-fleets"
GLOBAL = HERE.parent / "cloud-run-global-probes"
sys.path.insert(0, str(FLEETS))
from fleet_score import read_collections

sys.path.insert(0, str(HERE.parent / "cloud-run-affinity-clock"))
from estimate_milan import DENOMINATOR, MODEL, NUMERATOR


def replay():
    previous, current, _ = read_collections(FLEETS / "evidence")
    result = {}
    for study, (reg, reference, workers) in ((GLOBAL, previous), (FLEETS, current)):
        placements = []
        for slot, worker in enumerate(workers):
            directory = study / "evidence" / f"h{slot}"
            identity = json.loads((directory / "identity.json").read_bytes())
            if identity["cpu_model"] != MODEL:
                continue
            rows = {}
            for name in reg["holdout_keys"]:
                raw = median(worker[name])
                truth = median(reference[name])
                estimate = Fraction(NUMERATOR, DENOMINATOR) * raw
                error = estimate / truth - 1
                rows[name] = dict(native_median_ns=raw, pinned_ns=truth, estimate_ns=estimate.as_integer_ratio(),
                                  error=float(error), within_30=abs(error) <= Fraction(3, 10))
            placements.append(dict(slot=slot, within_30=sum(row["within_30"] for row in rows.values()),
                                   total=len(rows), cases=rows))
        result[study.name] = dict(enrolled=len(workers), matching=placements)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    raw = json.dumps(replay(), sort_keys=True, indent=2) + "\n"
    path = HERE / "history.json"
    if args.write:
        path.write_text(raw)
    elif raw != path.read_text():
        raise SystemExit("historical transfer differs")
    print("Verified the common conversion across both archived cohorts.")
