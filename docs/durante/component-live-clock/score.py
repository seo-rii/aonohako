"""Compare qualified product receipts with ordinary pinned sandbox CPU measurements."""
import argparse
from fractions import Fraction
import json
from pathlib import Path
from statistics import median


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def read(path):
    return json.loads(path.read_bytes())


def evaluate(registration, cloud, native):
    cases = registration["case_order"]
    require(len(cases) == len(set(cases)) == 32 and set(cases) == set(native["medians"]),
            "incomplete or duplicate case IDs")
    require(len(cloud) == len(cases) and {v["case"] for v in cloud} == set(cases)
            and native["rows"] == 224, "incomplete sandbox receipts")
    result = {}
    for row in cloud:
        case = row["case"]
        require(row["status"] == "Accepted" and row["within_limit"] is True
                and row["launches"] == 15 and row["restarts"] == 0 and len(row["scales"]) == 5,
                f"invalid fleet decision for {case}")
        estimate = Fraction(*row["reference_cpu_ns"])
        ref = native["medians"][case]["cpu_ns"]
        require(estimate > 0 and type(ref) is int and ref > 0, f"unusable CPU estimate for {case}")
        error = 100 * (estimate / ref - 1)
        result[case] = dict(estimate_ns=[estimate.numerator, estimate.denominator], native_ns=ref,
                            error_pct=float(error),
                            within_tolerance=abs(error) <= registration["absolute_error_limit_percent"])
    errors = [abs(v["error_pct"]) for v in result.values()]
    worst = max(cases, key=lambda name: abs(result[name]["error_pct"]))
    passed = sum(case["within_tolerance"] for case in result.values())
    return dict(qualification=passed == len(cases), passed=passed, total=len(cases), worst_case=worst,
                worst_error_pct=result[worst]["error_pct"], median_absolute_error_pct=median(errors),
                cases=result)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--registration", required=True, type=Path)
    cli.add_argument("--cloud", required=True, type=Path, help="the independently replayed decision set")
    cli.add_argument("--gce", required=True, type=Path, help="the audited pinned-native medians")
    options = cli.parse_args()
    print(json.dumps(evaluate(read(options.registration), read(options.cloud), read(options.gce)),
                     indent=2, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
