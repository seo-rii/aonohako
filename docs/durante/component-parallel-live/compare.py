"""Compare the two scheduled SDK runs against one unchanged pinned reference."""
import argparse
from collections import defaultdict
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
from statistics import median


def require(ok, message):
    if not ok:
        raise ValueError(message)


def measure(registration, decisions, native):
    schedule = registration["paired_order"]
    require(len(decisions) == len(schedule) == 16, "missing paired SDK decisions")
    cases = registration["performance_cases"]
    require(len(cases) == len(set(cases)) == 8, "invalid registered case set")
    require({tuple(row) for row in schedule} == {(case, mode) for case in cases for mode in ("serial", "parallel")},
            "invalid registered mode pairs")
    require(native["receipts_sha256"]["trials.jsonl"] == registration["gce_http_sha256"]
            and native["artifacts_sha256"] == registration["compiler_artifacts_sha256"],
            "different native reference or compiler artifacts")

    slots = decisions[0]["instances"]
    require(len(slots) == len(set(slots)) == 5, "five distinct worker instances required")
    results = defaultdict(dict)
    for expected, row in zip(schedule, decisions, strict=True):
        key, mode = expected
        require([row["case"], row["mode"]] == expected and row["instances"] == slots,
                "changed order or worker binding")
        require(row["status"] == "Accepted" and row["launches"] == 15 and row["restarts"] == 0
                and type(row["elapsed_ns"]) is int and row["elapsed_ns"] > 0,
                f"invalid SDK result for {key} {mode}")
        native_ns = native["medians"][key]["cpu_ns"]
        estimate = Fraction(*row["reference_cpu_ns"])
        require(estimate > 0 and type(native_ns) is int and native_ns > 0, "invalid CPU estimate")
        error = 100 * (estimate / native_ns - 1)
        results[key][mode] = dict(estimate_ns=[estimate.numerator, estimate.denominator],
                                  native_ns=native_ns, signed_error_percent=float(error),
                                  within_tolerance=abs(error) <= registration["tolerance_percent"],
                                  elapsed_ns=row["elapsed_ns"])
    speedups = {}
    for case, modes in results.items():
        speedups[case] = Fraction(modes["serial"]["elapsed_ns"], modes["parallel"]["elapsed_ns"])
    return dict(cases=results, faster_cases=sum(speed > 1 for speed in speedups.values()),
                median_paired_speedup=float(median(speedups.values())),
                worst_paired_speedup=float(min(speedups.values())),
                speedup={case: float(speed) for case, speed in speedups.items()},
                modes={mode: dict(
                    median_wall_ns=median(v[mode]["elapsed_ns"] for v in results.values()),
                    passing=sum(v[mode]["within_tolerance"] for v in results.values()),
                    max_absolute_error_percent=max(abs(v[mode]["signed_error_percent"]) for v in results.values()),
                ) for mode in ("serial", "parallel")})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registration", type=Path, default=Path(__file__).with_name("registration.json"))
    parser.add_argument("--native", required=True, type=Path)
    parser.add_argument("decisions", type=Path)
    args = parser.parse_args()
    registration = json.loads(args.registration.read_bytes())
    native = args.native.read_bytes()
    require(sha256(native).hexdigest() == registration["gce_audit_sha256"], "wrong sealed GCE audit")
    print(json.dumps(measure(registration, json.loads(args.decisions.read_bytes()), json.loads(native)),
                     indent=2, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
