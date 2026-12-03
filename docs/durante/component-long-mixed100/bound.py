"""Exact two-case certificates for any fixed nonnegative mixture of worker CPU components.

For every feature j, x[A,j]/truth[A] >= r*x[B,j]/truth[B]. Multiplying by any
nonnegative coefficients and summing gives the same inequality for the estimates.
To charge both within relative error e, (1+e)/(1-e) must therefore be at least r.
"""
import argparse
from collections import defaultdict
from fractions import Fraction
import importlib.util
from io import BytesIO
import json
from pathlib import Path
from statistics import median


def certificate(samples, labels):
    normalized = {name: [Fraction(value, truth) for value in feature] for name, (truth, feature) in samples.items()}
    candidates = []
    for first, high in normalized.items():
        for second, low in normalized.items():
            if first != second:
                ratios = [(a / b, index) for index, (a, b) in enumerate(zip(high, low, strict=True)) if b > 0]
                if ratios:
                    ratio, index = min(ratios)
                    candidates.append((ratio, first, second, index))
    ratio, first, second, index = max(candidates)
    lower = (ratio - 1) / (ratio + 1)
    # A feasible one-component price which balances the displayed pair exactly.
    coefficient = 2 / (normalized[first][index] + normalized[second][index])
    worst = max(abs(values[index] * coefficient - 1) for values in normalized.values())
    return dict(pair=[first, second], minimum_component_ratio=ratio.as_integer_ratio(),
                exact_lower_bound=lower.as_integer_ratio(), lower_bound_pct=float(100 * lower),
                component_ratios={name: (x / y).as_integer_ratio() if y else None
                                  for name, x, y in zip(labels, normalized[first], normalized[second], strict=True)},
                feasible_single_component=labels[index], feasible_coefficient=coefficient.as_integer_ratio(),
                feasible_max_error_pct=float(100 * worst), tight_over_all_cases=lower == worst)


def replay(folder, cloud, gce):
    path = folder.parent / "component-long-native/replay.py"
    spec = importlib.util.spec_from_file_location("long_native_bound_receipts", path)
    native = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(native)
    common = native.common
    reg = common.read(folder / "registration.json")
    meta = {r["case_id"]: r for r in common.read(folder / "request-manifest.json")["cases"]}
    bound = common.read(cloud / "verified-inputs.json")
    sha = common.digest((folder / "registration.json").read_bytes())
    assert bound["registration_sha256"] == sha and bound["manifest_sha256"] == reg["request_manifest_sha256"]
    reference = common.pinned(reg, meta, home=gce, freeze=bound["freeze"], registration_sha=sha)
    workers = common.read(cloud / "enrollment.json")
    assert [w["slot"] for w in workers] == list(range(5)) and len({w["instance"] for w in workers}) == 5
    slots = defaultdict(lambda: defaultdict(list))
    for row in common.lines(cloud / "http.jsonl.gz"):
        name = row["phase"]
        if row["path"] != "/execute" or meta[name]["language"] not in {"CPP20", "RUST2024"}:
            continue
        slot = row["slot"]
        assert row["http_status"] == 200 and row["expected_instance"] == row["response_instance"] == workers[slot]["instance"]
        assert row["request_sha256"] == meta[name]["request_sha256"] and row["rep"] == len(slots[name][slot])
        data = row["response_body"].encode()
        assert common.digest(data) == row["response_sha256"]
        a = common.require_match(common._terminal(BytesIO(data)), meta[name])
        user = a["wait_user_ns"] - a["rusage_baseline_user_ns"]
        system = a["wait_system_ns"] - a["rusage_baseline_system_ns"]
        assert min(user, system) >= 0 and user + system == a["wait_target_ns"]
        slots[name][slot].append((user + system, user, system))
    assert set(slots) == {n for n, c in meta.items() if c["language"] in {"CPP20", "RUST2024"}}
    raw, user, split, by_problem = {}, {}, {}, defaultdict(list)
    for name, cohort in slots.items():
        assert set(cohort) == set(range(5)) and all(len(v) == 3 for v in cohort.values())
        assert len(reference[name]) == 7 and all(isinstance(t, int) and t > 0 for t in reference[name])
        truth = median(reference[name])
        totals, users, systems = zip(*([median(v) for v in zip(*cohort[s], strict=True)] for s in range(5)), strict=True)
        raw[name], user[name], split[name] = (truth, totals), (truth, users), (truth, users + systems)
        by_problem[meta[name]["problem"]].append((truth, totals, users, systems))
    labels = [f"slot-{s}" for s in range(5)]
    def profile(group):
        return dict(cases=len(group), median_raw_over_reference_by_slot=[
            float(median(Fraction(t[s], r) for r, t, _, _ in group)) for s in range(5)],
            median_system_share_by_slot=[float(median(Fraction(y[s], t[s]) for _, t, _, y in group)) for s in range(5)])
    return dict(native_cases=len(raw), cpu_models=[w["install"]["cpu_model"] for w in workers],
                problems={p: profile(v) for p, v in sorted(by_problem.items())},
                raw=certificate(raw, labels), user=certificate(user, labels),
                separate_user_system=certificate(split, [f"{component}/{s}" for component in ("user", "system") for s in labels]))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("verification requires assertions")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--study", type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument("--cloud", type=Path)
    parser.add_argument("--gce", type=Path)
    args = parser.parse_args()
    folder = args.study.resolve()
    result = replay(folder, args.cloud or folder / "evidence/cloud", args.gce or folder / "evidence/gce")
    print(json.dumps(result, indent=2, sort_keys=True, allow_nan=False))
