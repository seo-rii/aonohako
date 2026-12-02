"""Score nested three-, five-, and seven-receipt prefixes without refitting."""
from fractions import Fraction
from statistics import median


COHORTS = ("a", "b")
SLOTS = tuple(range(5))
COUNTS = (3, 5, 7)
BLOCKS = 3
PER_BLOCK = 3
SAMPLES = BLOCKS * PER_BLOCK
NATIVE_REPEATS = 7
TOLERANCE = 30
CASES = frozenset(
    f"{runtime}-{problem}"
    for runtime in ("beam", "js", "jvm", "pypy")
    for problem in ("contest-fenwick", "dreaming-many-trees", "contest-kmp")
)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def registered_order(registration):
    ordered = registration["case_order_by_cohort"]
    require(set(ordered) == set(COHORTS), "exactly two separately enrolled cohorts are required")
    for cohort, order in ordered.items():
        require(len(order) == len(CASES) and set(order) == CASES,
                f"{cohort}: incomplete or repeated registered cases")
    require(registration.get("tolerance_percent", TOLERANCE) == TOLERANCE,
            "the registered tolerance is 30%")
    return ordered


def signed_percent(estimate, truth):
    return 100 * (estimate / truth - 1)


def score_case(samples_by_slot, reference, case):
    require(type(reference) is list and len(reference) == NATIVE_REPEATS
            and all(type(value) is int and value > 0 for value in reference),
            f"{case}: expected seven positive ordinary native samples")
    require(set(samples_by_slot) == set(SLOTS), f"{case}: expected five complete worker slots")
    for slot, samples in samples_by_slot.items():
        require(type(slot) is int and len(samples) == SAMPLES
                and all(isinstance(value, Fraction) and value > 0 for value in samples),
                f"{case}/{slot}: expected nine positive Fraction samples in receipt order")

    truth = median(reference)
    candidates = {}
    for count in COUNTS:
        slot_times = {slot: median(samples[:count]) for slot, samples in samples_by_slot.items()}
        estimate = sorted(slot_times.values())[1]
        error = signed_percent(estimate, truth)
        worst_repeat = max(abs(signed_percent(estimate, value)) for value in reference)
        candidates[str(count)] = (
            dict(estimate_ns=estimate.as_integer_ratio(), signed_error_percent=float(error),
                 within_tolerance=abs(error) <= TOLERANCE,
                 within_tolerance_for_every_native_repeat=worst_repeat <= TOLERANCE,
                 worst_native_repeat_error_percent=float(worst_repeat),
                 slot_median_ns={slot: value.as_integer_ratio() for slot, value in slot_times.items()}),
            error,
        )
    return candidates


def summarize(samples, tolerance=TOLERANCE):
    errors = [abs(error) for _, error in samples]
    return dict(
        passing=sum(result["within_tolerance"] for result, _ in samples),
        total=len(samples),
        robust_against_each_native_repeat=sum(result["within_tolerance_for_every_native_repeat"]
                                              for result, _ in samples),
        worst_absolute_error_percent=float(max(errors)),
        minimum_tolerance_margin_percentage_points=float(tolerance - max(errors)),
        median_absolute_error_percent=float(median(errors)),
    )


def compare(registration, cohorts, reference):
    order = registered_order(registration)
    require(set(cohorts) == set(COHORTS), "both enrolled cohort samples are required")
    require(set(reference) == CASES, "ordinary native reference does not cover the registered cases")
    results = {}
    all_candidates = {str(count): [] for count in COUNTS}
    for cohort in COHORTS:
        require(set(cohorts[cohort]) == CASES, f"{cohort}: incomplete observed case set")
        cases = {}
        by_count = {str(count): [] for count in COUNTS}
        for case in order[cohort]:
            values = reference[case]
            candidates = score_case(cohorts[cohort][case], values, case)
            cases[case] = dict(ordinary_native_median_ns=median(values), ordinary_native_range_ns=(min(values), max(values)),
                               candidates={key: result for key, (result, _) in candidates.items()})
            for key, value in candidates.items():
                by_count[key].append(value)
                all_candidates[key].append(value)
        results[cohort] = dict(
            actual_stock_verdict_blocks=len(CASES) * BLOCKS,
            actual_target_launches=len(CASES) * len(SLOTS) * SAMPLES,
            cases=cases,
            counts={key: summarize(values) for key, values in by_count.items()},
        )
    counts = {}
    for count in COUNTS:
        key = str(count)
        aggregate = summarize(all_candidates[key])
        gate = all(results[cohort]["counts"][key]["passing"] == len(CASES) for cohort in COHORTS)
        counts[key] = dict(**aggregate, passed_both_cohorts=gate,
                           scored_receipts=len(COHORTS) * len(CASES) * len(SLOTS) * count,
                           target_launches_per_hypothetical_decision=len(SLOTS) * count)
    return dict(cohorts=results, counts=counts,
                selected_smallest_count=next((n for n in COUNTS if counts[str(n)]["passed_both_cohorts"]), None),
                actual_target_launches=sum(value["actual_target_launches"] for value in results.values()),
                stock_verdict_blocks=sum(value["actual_stock_verdict_blocks"] for value in results.values()),
                tolerance_percent=TOLERANCE, samples_collected_per_worker_per_case=SAMPLES)
