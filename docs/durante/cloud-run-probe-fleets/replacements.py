"""Replay every one-worker replacement in each of two receipted Cloud Run enrollments."""
import argparse
from collections import Counter, defaultdict
from fractions import Fraction
import json
from statistics import median

from export_reference import export_reference
from fleet_score import HERE, PREVIOUS, calibrate, read_collections


def fleets(count):
    """Yield the enrolled baseline, then evict each original slot for each outsider."""
    baseline = tuple(range(count))
    yield None, None, baseline
    for removed in baseline:
        for added in range(count, 12):
            yield removed, added, tuple(slot for slot in baseline if slot != removed) + (added,)


def describe(case, error, truth, removed, added):
    return dict(case=case, removed=removed, added=added, relative_error=float(error),
                reference_ns=truth, estimate_ns=list(((1 + error) * truth).as_integer_ratio()))


def trimmed_mean(times):
    ordered = sorted(times)
    if len(ordered) != 5:
        raise ValueError("the trimmed-mean comparator requires five workers")
    return sum(ordered[1:4], Fraction()) / 3


def score(count, observations, truths, languages, aggregate=median):
    fleet_rows = []
    missed_cases = Counter()
    over_30 = 0
    worst_by_case = {}
    worst = lowest = highest = None
    for removed, added, slots in fleets(count):
        errors = {case: aggregate(times[i] for i in slots) / truths[case] - 1
                  for case, times in observations.items()}
        missed = [case for case, error in errors.items() if abs(error) > Fraction(3, 10)]
        case = max(errors, key=lambda case: abs(errors[case]))
        detail = describe(case, errors[case], truths[case], removed, added)
        record = dict(removed=removed, added=added, within_30=len(errors) - len(missed),
                      worst_case=case, worst_signed_error=float(errors[case]))
        if removed is None:
            baseline = dict(cases=len(errors), within_30=record["within_30"], worst=detail, missed=missed)
            continue
        if missed:
            record["missed"] = missed
        fleet_rows.append(record)
        over_30 += sum(errors[case] > 0 for case in missed)
        if worst is None or abs(errors[case]) > worst[0]:
            worst = abs(errors[case]), detail
        low = min(errors, key=errors.get)
        high = max(errors, key=errors.get)
        if lowest is None or errors[low] < lowest[0]:
            lowest = errors[low], describe(low, errors[low], truths[low], removed, added)
        if highest is None or errors[high] > highest[0]:
            highest = errors[high], describe(high, errors[high], truths[high], removed, added)
        missed_cases.update(missed)
        for case in missed:
            error = errors[case]
            if case not in worst_by_case or abs(error) > worst_by_case[case][0]:
                worst_by_case[case] = abs(error), describe(case, error, truths[case], removed, added)
    by_runtime = defaultdict(Counter)
    for case, n in missed_cases.items():
        by_runtime[languages[case]].update(distinct_cases=1, missed_comparisons=n)
    return dict(baseline=baseline,
                replacements=dict(fleets=len(fleet_rows), all_cases_pass=sum(
                    row["within_30"] == len(truths) for row in fleet_rows),
                    comparisons=len(fleet_rows) * len(truths),
                    within_30=sum(row["within_30"] for row in fleet_rows),
                    over_30=over_30, under_minus_30=sum(missed_cases.values()) - over_30,
                    worst=worst[1], lowest=lowest[1], highest=highest[1], missed_by_runtime=dict(by_runtime),
                    missed_cases={case: dict(language=languages[case], fleets=n, worst=worst_by_case[case][1])
                                  for case, n in sorted(missed_cases.items())}),
                fleets=fleet_rows)


def evaluate():
    fixed = export_reference(PREVIOUS)
    first, second, _ = read_collections(HERE / "evidence")
    studies = {}
    for study, (reg, reference, workers) in zip(("247", "249"), (first, second), strict=True):
        keys = reg["control_keys"]
        if keys != fixed["control_keys"]:
            raise ValueError("changed enrollment probes")
        profiles = calibrate(fixed["reference"], [[worker[k] for k in keys] for worker in workers],
                             selection="enrolled")
        languages = {c["case"]: c["language"] for c in reg["cases"]}
        truths = {k: median(reference[k]) for k in reg["holdout_keys"]}
        observations = {k: [p.scale * median(workers[p.slot][k]) for p in profiles] for k in truths}
        studies[study] = {f"first{count}": score(count, observations, truths, languages) for count in (5, 7)}
        studies[study]["trimmed5"] = score(5, observations, truths, languages, trimmed_mean)
    return dict(reference_sha256=fixed["source"]["receipt_sha256"], studies=studies)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--write", action="store_true")
    args = cli.parse_args()
    result = json.dumps(evaluate(), indent=2, sort_keys=True, allow_nan=False) + "\n"
    path = HERE / "replacement-results.json"
    if args.write:
        path.write_text(result)
    elif result != path.read_text():
        raise SystemExit("recorded replacement scores differ")
    print("Verified the two enrollments and every single-worker replacement.")
