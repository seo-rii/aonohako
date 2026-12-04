"""Apply the expanded study's inclusive OR gate to independently audited observations."""

import argparse
from collections import Counter
from fractions import Fraction
import json
from pathlib import Path
from statistics import median

from prepare import ABSOLUTE_NS, GCE_REPEATS, RELATIVE_GATE, case_rows
from verdicts import verdict_report


RELATIVE = Fraction(*RELATIVE_GATE)
COMPARATORS = ("startup", "ordinary")


def positive_int(value):
    return type(value) is int and value > 0


def estimate_ns(value):
    if positive_int(value):
        return Fraction(value)
    if isinstance(value, list) and len(value) == 2 and all(positive_int(part) for part in value):
        return Fraction(*value)
    return None


def comparison(estimate, reference):
    estimate = estimate_ns(estimate)
    if estimate is None or reference is None:
        return dict(available=False, passed=False, within_relative=False, within_absolute=False)
    delta = estimate - reference
    absolute = abs(delta) <= ABSOLUTE_NS
    relative = abs(delta) <= RELATIVE * reference
    return dict(available=True, estimate_ns=estimate.as_integer_ratio(), error_ns=delta.as_integer_ratio(),
                within_relative=relative, within_absolute=absolute, passed=absolute or relative)


def score(registered, observations):
    by_id = {}
    registered_ids = {case["case_id"] for case in registered}
    if len(registered_ids) != len(registered):
        raise ValueError("duplicate registered case")
    for row in observations:
        name = row["case_id"]
        if name not in registered_ids or name in by_id:
            raise ValueError(f"unknown or duplicate observation for {name}")
        by_id[name] = row

    rows, summaries = {}, {}
    for case in registered:
        name, language = case["case_id"], case["language"]
        observed = by_id.get(name, {})
        bound = observed.get("request_sha256") == case["request_sha256"]
        samples = observed.get("gce_samples_ns", []) if bound else []
        reference = (median(samples) if isinstance(samples, list) and len(samples) == GCE_REPEATS
                     and all(positive_int(sample) for sample in samples) else None)
        row = {"language": language, "reference_ns": reference}
        for key in COMPARATORS:
            estimate = observed.get(key + "_ns") if bound and observed.get(key + "_valid") is True else None
            summary = comparison(estimate, reference)
            row[key] = summary
            for group in ("all", language):
                counts = summaries.setdefault(group, {}).setdefault(key, Counter(enrolled=0, available=0,
                    within_relative=0, within_absolute=0, absolute_only=0, passed=0))
                counts.update(enrolled=1, available=summary["available"], passed=summary["passed"],
                              within_relative=summary["within_relative"], within_absolute=summary["within_absolute"],
                              absolute_only=summary["within_absolute"] and not summary["within_relative"])
        rows[name] = row
    return dict(gate=dict(absolute_ns=ABSOLUTE_NS, relative=RELATIVE.as_integer_ratio(), combination="or"),
                summaries=summaries, cases=rows)


def combined_report(registered, observations, verdict_cases, verdict_observations):
    for field in ("case_id", "request_sha256"):
        if {row[field] for row in registered} & {row[field] for row in verdict_cases}:
            raise ValueError(f"CPU and verdict registrations share a {field}")
    accuracy = score(registered, observations)
    negatives = verdict_report(verdict_cases, verdict_observations)
    return dict(accuracy=accuracy, negative_verdicts=negatives, qualifies={
        key: negatives["qualifies"] and accuracy["summaries"]["all"][key]["passed"] == len(registered)
        for key in COMPARATORS
    })


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("request_manifest", type=Path)
    parser.add_argument("audited_observations", type=Path)
    parser.add_argument("--verdict-manifest", type=Path)
    parser.add_argument("--verdict-observations", type=Path)
    args = parser.parse_args()
    if bool(args.verdict_manifest) != bool(args.verdict_observations):
        parser.error("--verdict-manifest and --verdict-observations must be provided together")
    cases = case_rows(args.request_manifest, "input_sha256")
    observations = json.loads(args.audited_observations.read_bytes())["cases"]
    if args.verdict_manifest:
        verdict_cases = json.loads(args.verdict_manifest.read_bytes())["cases"]
        verdict_observations = json.loads(args.verdict_observations.read_bytes())["cases"]
        report = combined_report(cases, observations, verdict_cases, verdict_observations)
    else:
        report = score(cases, observations)
    print(json.dumps(report, indent=2, sort_keys=True, allow_nan=False))
