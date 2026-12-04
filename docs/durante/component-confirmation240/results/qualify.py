"""Apply the sealed 240-case timing gate and all six negative verdict targets."""

import argparse
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
STUDY = HERE.parent
sys.path.insert(0, str(STUDY))

from score import COMPARATORS, case_rows, score
from verdicts import verdict_report


CLOUD_TARGETS = tuple(f"cloud-standard-v1-slot-{slot}" for slot in range(5))
TARGETS = (*CLOUD_TARGETS, "gce-ordinary")


def read(path):
    return json.loads(path.read_bytes())


def registered_cases(registration_path=STUDY / "registration.json"):
    registration = read(registration_path)
    manifest = STUDY / "request-manifest.json"
    verdict_manifest = STUDY / "verdict-manifest.json"
    for path, key in [(manifest, "request_manifest_sha256"), (verdict_manifest, "verdict_manifest_sha256")]:
        if sha256(path.read_bytes()).hexdigest() != registration[key]:
            raise ValueError(f"{path.name} differs from the registration")
    return case_rows(manifest, "input_sha256"), read(verdict_manifest)["cases"]


def combined_report(timing_cases, timing_observations, verdict_cases, verdict_observations):
    for field in ("case_id", "request_sha256"):
        if {row[field] for row in timing_cases} & {row[field] for row in verdict_cases}:
            raise ValueError(f"timing and verdict registrations share a {field}")
    by_target = defaultdict(list)
    for row in verdict_observations:
        target = row["target"]
        if target not in TARGETS:
            raise ValueError(f"unknown target {target!r}")
        by_target[target].append(row)
    negative = {target: verdict_report(verdict_cases, by_target[target]) for target in TARGETS}
    accuracy = score(timing_cases, timing_observations)
    verdict_passes = sum(report["total"]["passed"] for report in negative.values())
    verdict_total = len(verdict_cases) * len(TARGETS)
    return {
        "accuracy": accuracy,
        "negative_verdicts": {"passed": verdict_passes, "total": verdict_total},
        "qualifies": {
            key: verdict_passes == verdict_total
            and accuracy["summaries"]["all"][key]["passed"] == len(timing_cases)
            for key in COMPARATORS
        },
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("timing_observations", type=Path)
    parser.add_argument("verdict_observations", type=Path)
    args = parser.parse_args()
    timing, verdicts = registered_cases()
    report = combined_report(timing, read(args.timing_observations)["cases"],
                             verdicts, read(args.verdict_observations)["cases"])
    print(json.dumps(report, indent=2, sort_keys=True, allow_nan=False))
