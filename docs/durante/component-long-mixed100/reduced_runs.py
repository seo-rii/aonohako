"""Offline projection from the first one, two or three actual executions on each of five workers."""

import argparse
from collections import Counter, defaultdict
from fractions import Fraction
import importlib.util
from io import BytesIO
import json
from pathlib import Path
from statistics import median


def module(path):
    spec = importlib.util.spec_from_file_location(path.parent.name + "_" + path.stem, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def estimate(startup, fixed, language, slots, rates, probes, repeats):
    """Compute arithmetic medians separately for each measured component, then rank the workers."""
    if set(slots) != set(range(5)) or not 1 <= repeats <= 3:
        raise ValueError("expected one to three actual executions from each of five slots")
    raw, aligned, memory, user, calibrated = [], [], [], [], []
    for slot in range(5):
        attempts = slots[slot][:repeats]
        if len(attempts) != repeats:
            raise ValueError("incomplete projected group")
        raw.append(median(Fraction(a["wait_target_ns"]) for a in attempts))
        aligned.append(median(startup.launch_price(a, rates[slot], Counter())[0][1] for a in attempts))
        memory.append(median(startup.memory.memory_observation(a) for a in attempts))
        user.append(median(Fraction(a["wait_user_ns"] - a["rusage_baseline_user_ns"]) for a in attempts))
        calibrated.append(user[-1] * rates[slot][0])
    raw2 = sorted(raw)[1]
    a2, a3 = sorted(aligned)[1:3]
    runtime = startup.RUNTIME[language]
    boot = startup.observed_boot(probes, runtime) if runtime else None
    initial = startup.price(raw2, a2, a3, sorted(memory)[1], language, boot)
    user_weight = min(1, max(0, 5 * (sorted(user)[1] / raw2 - Fraction(1, 2))))
    time_weight = raw2**2 / (raw2**2 + fixed.TRANSITION_NS**2)
    result = initial + user_weight * time_weight * (sorted(calibrated)[1] - initial)
    if repeats == 3:
        assert fixed.price(initial, raw2, slots, {s: r[0] for s, r in rates.items()}) == result
    return result


def replay(folder):
    native = module(folder.parent / "component-long-native/replay.py")
    fixed = module(folder.parent / "component-long-mixed100/price.py")
    common = native.common
    primary = native.replay(folder)["cases"]
    meta = {r["case_id"]: r for r in common.read(folder / "request-manifest.json")["cases"]}
    reference = common.read(folder.parents[2] / "python/aonohako/component_reference.json")["medians"]
    evidence = folder / "evidence/cloud"
    rates, probes, cases = {}, {}, defaultdict(lambda: defaultdict(list))
    launches = Counter()
    for row in common.lines(evidence / "http.jsonl.gz"):
        case, slot = row["phase"], row["slot"]
        if row["path"] == "/internal/clock-probes" and row.get("http_status") == 200:
            ctrl = json.loads(row["response_body"])
            sc = common._scales(reference, ctrl["probes"], ctrl["component_probes"])
            rates[slot], probes[slot] = (sc.user, sc.system), ctrl["probes"]
        if row["path"] == "/execute":
            launches[case] += 1
            if "estimate_ns" in primary[case]:
                group = cases[case][slot]
                assert row["rep"] == len(group)
                terminal = common._terminal(BytesIO(row["response_body"].encode()))
                group.append(common.require_match(terminal, meta[case]))
    outputs = {}
    for repeats in (1, 2, 3):
        projected, consumed = {}, 0
        for case, row in primary.items():
            value = {"within_30": False}
            if "estimate_ns" in row and row["valid_reference"]:
                assert launches[case] == row["launches"] == 15
                cpu = estimate(native.startup, fixed, meta[case]["language"], cases[case], rates, probes, repeats)
                value = native.metric(cpu, row["gce_median_ns"])
                consumed += 5 * repeats
            projected[case] = value
        outputs[str(repeats)] = dict(passed=sum(x["within_30"] for x in projected.values()),
                                     observed_launches_used_for_estimates=consumed, cases=projected)
    return dict(registered_cases=len(primary), actual_execute_requests=sum(launches.values()), projections=outputs)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("verification requires assertions")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--study", type=Path, default=Path(__file__).resolve().parent)
    args = parser.parse_args()
    print(json.dumps(replay(args.study.resolve()), indent=2, sort_keys=True, allow_nan=False))
