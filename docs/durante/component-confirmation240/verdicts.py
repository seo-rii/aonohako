"""Compare independent ordinary-execution verdicts alongside the CPU accuracy study."""

import argparse
from collections import Counter
import json
from pathlib import Path
import re


EXPECTED = {"Runtime Error", "Memory Limit Exceeded"}


def verdict_report(registered, observations):
    if not registered:
        raise ValueError("expected at least one registered negative verdict case")
    cases = {}
    request_hashes = set()
    for row in registered:
        name = row["case_id"]
        request = row["request_sha256"]
        if (not re.fullmatch(r"[a-z0-9-]+", name) or name in cases
                or row["expected_status"] not in EXPECTED
                or not re.fullmatch(r"[a-f0-9]{64}", request) or request in request_hashes):
            raise ValueError(f"invalid registered negative verdict case {name!r}")
        cases[name] = row
        request_hashes.add(request)

    observed = {}
    for row in observations:
        name = row["case_id"]
        if name not in cases or name in observed:
            raise ValueError(f"unknown or duplicate verdict observation for {name}")
        observed[name] = row

    results, by_status = {}, {}
    overall = Counter(enrolled=0, passed=0)
    for name, case in cases.items():
        row = observed.get(name)
        expected = case["expected_status"]
        actual = None
        passed = False
        if row is None:
            reason = "missing"
        elif row.get("request_sha256") != case["request_sha256"]:
            reason = "request_mismatch"
        elif row.get("transport_error") or row.get("status") in (None, "Unavailable"):
            reason = "transport_unavailable"
        else:
            actual = row["status"]
            if type(actual) is not str or not actual:
                raise ValueError(f"invalid verdict observation for {name}")
            passed = actual == expected
            reason = "match" if passed else "wrong_status"
        results[name] = dict(language=case["language"], expected_status=expected,
                             status=actual, reason=reason, passed=passed)
        summary = by_status.setdefault(expected, Counter(enrolled=0, passed=0))
        for counts in (summary, overall):
            counts.update(enrolled=1, passed=passed)
            if not passed:
                counts[reason] += 1

    return dict(total=overall, by_expected_status=by_status, cases=results,
                qualifies=overall["passed"] == overall["enrolled"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("registration", type=Path)
    parser.add_argument("audited_observations", type=Path)
    args = parser.parse_args()
    expected = json.loads(args.registration.read_bytes())["cases"]
    observed = json.loads(args.audited_observations.read_bytes())["cases"]
    print(json.dumps(verdict_report(expected, observed), indent=2, sort_keys=True, allow_nan=False))
