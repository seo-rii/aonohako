"""Rescore the public 240-case projections and apply the frozen RSS shadow offline."""

from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import sys


HERE = Path(__file__).resolve().parent
STUDY = HERE.parent
sys.path.insert(0, str(STUDY))

from score import case_rows, combined_report, comparison, estimate_ns, score


NATIVE = {"CPP20", "RUST2024"}
CLOUD_TARGETS = [f"cloud-standard-v1-slot-{slot}" for slot in range(5)]
TARGETS = CLOUD_TARGETS + ["gce-ordinary"]


def read(path):
    return json.loads(path.read_bytes())


def peak_rss(slots):
    if len(slots) != 5 or any(len(samples) != 3 for samples in slots):
        raise ValueError("expected three peak RSS readings for each of five slots")
    if any(type(value) is not int or value < 0 for samples in slots for value in samples):
        raise ValueError("peak RSS readings must be nonnegative integers")
    return median(median(samples) for samples in slots)


def shadow(estimate, peak_kib, model):
    if model["mode"] != "one_gate" or model["feature"] != "rss_kb":
        raise ValueError("unexpected shadow model")
    high = model["high"]
    if peak_kib > Fraction(*high["knot"]):
        return estimate * Fraction(high["option"], 40)
    return estimate


def replay():
    registration = (STUDY / "registration.json").read_bytes()
    inputs = read(HERE / "analysis-inputs.json")
    if sha256(registration).hexdigest() != inputs["source_digests"]["registration_sha256"]:
        raise ValueError("public observations do not belong to this registration")
    manifest = STUDY / "request-manifest.json"
    if sha256(manifest.read_bytes()).hexdigest() != json.loads(registration)["request_manifest_sha256"]:
        raise ValueError("timing manifest differs from the registration")
    cases = case_rows(manifest, "input_sha256")
    observations = read(HERE / "timing-observations.json")["cases"]
    verdict_cases = read(STUDY / "verdict-manifest.json")["cases"]
    verdict_observations = read(HERE / "gce-verdicts.json")["cases"]
    baseline = combined_report(cases, observations, verdict_cases, verdict_observations)
    baseline_cases = baseline["accuracy"]["cases"]
    missing = {case for case, row in baseline_cases.items() if not row["startup"]["available"]}
    misses = {case for case, row in baseline_cases.items() if row["startup"]["available"] and not row["startup"]["passed"]}
    limits = inputs["retry_http_429s_by_case"]
    if set(limits) != missing or any(count != 5 for count in limits.values()):
        raise ValueError("429 projections do not account for every unavailable timing case")
    if set(inputs["available_outlier_details"]) != misses:
        raise ValueError("outlier projections do not match the successful timing observations")
    native = {case for case, row in baseline_cases.items() if row["language"] in NATIVE and row["startup"]["available"]}
    rss = inputs["retry_native_peak_rss_kib"]
    if set(rss) != native:
        raise ValueError("peak RSS projections do not cover the available native timing cases")
    models = inputs["native_candidate_training"]["models"]
    candidate, = (model for model in models if model["name"] == "one_gate")
    model = candidate["rule"]
    shadow_observations = []
    for row in observations:
        case = row["case_id"]
        if case in native:
            value = shadow(estimate_ns(row["startup_ns"]), peak_rss(rss[case]), model)
            row = dict(row, startup_ns=list(value.as_integer_ratio()))
        shadow_observations.append(row)
    shadow_results = score(cases, shadow_observations)
    shadow_cases = shadow_results["cases"]
    gains = sorted(case for case in missing | misses if shadow_cases[case]["startup"]["passed"])
    losses = sorted(case for case, row in baseline_cases.items()
                    if row["startup"]["passed"] and not shadow_cases[case]["startup"]["passed"])
    if shadow_results["summaries"]["all"]["startup"]["passed"] != candidate["retry_total_passes"]:
        raise ValueError("shadow score differs from the independently archived replay")

    earlier = inputs["earlier_fleet_only"]
    if set(earlier) != missing:
        raise ValueError("earlier fleet projections must cover only missing complete-retry cases")
    earlier_baseline = earlier_shadow = 0
    for case, entry in earlier.items():
        row = baseline_cases[case]
        value = estimate_ns(entry["startup_ns"])
        if value is None or row["reference_ns"] is None:
            raise ValueError(f"missing earlier-fleet estimate or reference for {case}")
        earlier_baseline += comparison(entry["startup_ns"], row["reference_ns"])["passed"]
        if row["language"] in NATIVE:
            value = shadow(value, entry["native_peak_rss_kib"], model)
        earlier_shadow += comparison(list(value.as_integer_ratio()), row["reference_ns"])["passed"]

    matrix = inputs["negative_status_by_target"]
    if set(matrix) != {row["case_id"] for row in verdict_cases} or any(set(row) != set(TARGETS) for row in matrix.values()):
        raise ValueError("negative verdict projections must cover every case and all six targets")
    statuses = {row["case_id"]: row["status"] for row in verdict_observations}
    if any(statuses[case] != row["gce-ordinary"] for case, row in matrix.items()):
        raise ValueError("GCE verdict projection differs between the reports")
    verdict_total = len(verdict_cases) * len(TARGETS)
    verdict_matches = sum(matrix[row["case_id"]][target] == row["expected_status"]
                          for row in verdict_cases for target in TARGETS)
    diagnostic = inputs["historical_diagnostics"]
    if (set(diagnostic) != {row["case_id"] for row in read(STUDY / "diagnostic-manifest.json")["cases"]}
            or any(set(row) != set(TARGETS) for row in diagnostic.values())):
        raise ValueError("historical diagnostic projections must cover every case and all six targets")
    diagnostic_summary = {}
    for case, row in diagnostic.items():
        reference = row["gce-ordinary"]
        ranked = sorted(row[target] for target in CLOUD_TARGETS)
        diagnostic_summary[case] = {
            "first_cloud": comparison(row[CLOUD_TARGETS[0]], reference),
            "raw_second": comparison(ranked[1], reference),
        }
    return {
        "registered_gate_qualified": baseline["qualifies"],
        "complete_retry": baseline["accuracy"]["summaries"],
        "http_429_timing_cases": len(missing),
        "http_429_attempts": sum(limits.values()),
        "startup_outside_gate": sorted(misses),
        "negative_verdicts": {"passed": verdict_matches, "total": verdict_total},
        "historical_diagnostics": diagnostic_summary,
        "single_fleet_shadow": {"counts": shadow_results["summaries"]["all"]["startup"], "gains": gains, "losses": losses},
        "retrospective_cross_fleet": {
            "qualification": False,
            "earlier_fleet_cases": len(earlier),
            "earlier_fleet_passes_released": earlier_baseline,
            "earlier_fleet_passes_shadow": earlier_shadow,
            "released_passes": baseline["accuracy"]["summaries"]["all"]["startup"]["passed"] + earlier_baseline,
            "shadow_passes": shadow_results["summaries"]["all"]["startup"]["passed"] + earlier_shadow,
        },
    }


if __name__ == "__main__":
    print(json.dumps(replay(), indent=2, sort_keys=True, allow_nan=False))
