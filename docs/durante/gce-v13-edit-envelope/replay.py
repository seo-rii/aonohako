"""Replay three reference intervals against completed estimates and actual bounded HTTP verdicts."""
import argparse
from collections import Counter, defaultdict
from fractions import Fraction
import json
from pathlib import Path
import runpy
from statistics import median

import prepare

HERE = Path(__file__).resolve().parent
paired = runpy.run_path(str(HERE.parent / "gce-v13-paired-reference/replay.py"))
read, require, sha = paired["read"], paired["require"], paired["sha"]
PUBLIC, SLOW = prepare.PUBLIC, prepare.SLOW
HISTORICAL_COMMIT = "0cc671ae20f2d018765abb2ec049bfed663ec6f9"
HISTORICAL_REG = "e1df95921b247efd56ede73aced5bdc404dd2cba30f66459ef205fa58f637cac"
FREEZE = "d3ec17fe28035c964e43fc25d54bf6ea41608369"
REGISTRATION = "4204845892b500333c5dcecd1c4b3d90c2d2b08c278ce64c73762f21f81d30b6"


def ratios(rows, *, time_only=False):
    require(rows and all(r["native_ac"] for r in rows), "calibration requires completed native runs")
    return [Fraction(r["native_ns"], 1 if time_only else r["estimate_ns"]) for r in rows]


def train(*, time_only=False):
    directory = prepare.MEMORY
    reg, plan = read(directory / "registration.json"), read(directory / "plan.json")
    require(sha((directory / "registration.json").read_bytes()) == HISTORICAL_REG and
            sha((directory / "plan.json").read_bytes()) == reg["payload"]["plan.json"], "different training cases")
    hosts = read(directory / "evidence/infrastructure.json")
    low, high = Fraction(1), Fraction(1)
    for phase, host in hosts.items():
        samples, _ = paired["read_boot"](phase, host, plan, reg, None, evidence=directory / "evidence",
                                         registration_commit=HISTORICAL_COMMIT)
        for size in plan["protocol"]["sizes"]:
            key = ("edit-memory", size)
            ref = (ratios(samples[key, "two-row", "before", "ample"], time_only=time_only)
                   + ratios(samples[key, "full16", "alternatives", "ample"], time_only=time_only))
            hold = [r for solver in ("full-table", "one-row", "antidiagonal")
                    for r in ratios(samples[key, solver, "alternatives", "ample"], time_only=time_only)]
            require(len(ref) == 8 and len(hold) == 9, "missing historical ample control")
            low, high = min(low, min(hold) / min(ref)), max(high, max(hold) / max(ref))
    return low, high


def intervals(fast, slow, expansion):
    point = Fraction(median(r["native_ns"] for r in fast), median(r["estimate_ns"] for r in fast))
    first, second = ratios(fast), ratios(slow)
    both = first + second
    low, high = min(both), max(both)
    return {"point": (point, point), "fast_only": (min(first), max(first)), "dual": (low, high),
            "expanded": (low * expansion[0], high * expansion[1])}


def decide(estimate, bounds, deadline):
    low, high = bounds
    if estimate * high <= deadline:
        return "AC"
    if estimate * low > deadline:
        return "TLE"
    return "defer"


def consensus(values):
    return values[0] if all(v == values[0] for v in values) else "mixed"


def tally(native, predicted, counts):
    group_actual, group_prediction = consensus(native), consensus(predicted)
    cell_counts, requests = counts["cells"], counts["requests"]
    if group_actual == "mixed":
        cell_counts["native_mixed"] += 1
        cell_counts["issued_on_native_mixed"] += any(v != "defer" for v in predicted)
    if group_prediction in ("mixed", "defer"):
        cell_counts[group_prediction] += 1
    elif group_actual != "mixed":
        cell_counts[("correct_" if group_actual == group_prediction else "wrong_") + group_prediction] += 1
    for truth, result in zip(native, predicted, strict=True):
        outcome = "defer" if result == "defer" else ("correct_" if truth == result else "wrong_") + result
        requests[outcome] += 1


def empty_counts():
    return dict(requests=Counter(), cells=Counter())


def qualifies(scores):
    cells, requests = scores["cells"], scores["requests"]
    return (not any(requests[k] for k in ("wrong_AC", "wrong_TLE")) and not cells["mixed"]
            and not cells["issued_on_native_mixed"] and cells["correct_AC"] > 0 and cells["correct_TLE"] > 0)


def evaluate(protocol, samples, expansion, time_only_expansion):
    groups, totals, factors, changes = {}, defaultdict(dict), defaultdict(dict), defaultdict(Counter)
    native_only = dict(counts=empty_counts(), identical_decisions=0, differing_decisions=0)
    matched = set(protocol["controlled_payload"]["solvers"])
    for size in protocol["sizes"]:
        key, slow_key = (PUBLIC, size), (SLOW, size)
        fast = samples[key, "two-row", "before", "ample"]
        slow = samples[slow_key, "full16", "before", "ample"]
        ranges = intervals(fast, slow, expansion)
        reference_times = [r["native_ns"] for r in fast + slow]
        time_bounds = (min(reference_times) * time_only_expansion[0], max(reference_times) * time_only_expansion[1])
        timing = {}
        for name, k, initial in [("two-row", key, fast), ("full16", slow_key, slow)]:
            timing[name] = {stage:median(r["native_ns"] for r in rows) for stage, rows in
                            [("before", initial), ("after", samples[k, name, "after", "ample"])]}
        by_solver = {}
        for solver in protocol["problems"][PUBLIC]["solvers"][1:]:
            rows = samples[key, solver, "alternatives", "ample"]
            observed = ratios(rows)
            residual = Fraction(median(r["native_ns"] for r in rows), median(r["estimate_ns"] for r in rows))
            cases = {}
            for factor in protocol["factors"]:
                trials = samples[key, solver, "alternatives", factor]
                deadline = paired["guest"]["deadline"](factor, [r["native_ns"] for r in fast], protocol["ample_ms"])
                native = ["AC" if r["native_ac"] else "TLE" for r in trials]
                decisions = {name: [decide(r["estimate_ns"], bounds, deadline * 1_000_000) for r in trials]
                             for name, bounds in ranges.items()}
                for method, preds in decisions.items():
                    for population in (["all", "matched"] if solver in matched else ["all"]):
                        tally(native, preds, totals[population].setdefault(method, empty_counts()))
                    tally(native, preds, factors[factor].setdefault(method, empty_counts()))
                absolute_decision = decide(1, time_bounds, deadline * 1_000_000)
                tally(native, [absolute_decision] * len(native), native_only["counts"])
                equal = sum(choice == absolute_decision for choice in decisions["expanded"])
                native_only["identical_decisions"] += equal
                native_only["differing_decisions"] += len(native) - equal
                for other in ["point", "dual"]:
                    for prior, new, actual in zip(decisions[other], decisions["expanded"], native, strict=True):
                        if prior != "defer" and new == "defer":
                            changes[other]["withheld_correct" if prior == actual else "withheld_error"] += 1
                        if new != "defer" and new != actual and prior != new:
                            changes[other]["new_error"] += 1
                cases[factor] = dict(limit_ms=deadline, native=native, predictions=decisions)
            by_solver[solver] = dict(ample_native_ns=median(r["native_ns"] for r in rows),
                                     ample_native_per_estimate=str(residual), ample_range=list(map(str, (min(observed),max(observed)))),
                                     ample_median_captured={name:low<=residual<=high for name,(low,high) in ranges.items()},
                                     cells=cases)
        groups[str(size)] = dict(bounds={k:list(map(str,v)) for k,v in ranges.items()},
                                 reference_native_median_ns=timing, held_out=by_solver)
    return dict(groups=groups, totals=totals, by_factor=factors, changes_vs_expanded=changes,
                posthoc_reference_time_only=native_only,
                passes={pop:{model:qualifies(stats) for model,stats in all_stats.items()}
                        for pop,all_stats in totals.items()})


def replay(payload=None):
    reg, plan, p = read(HERE / "registration.json"), read(HERE / "plan.json"), read(HERE / "protocol.json")
    source, old_reg = read(prepare.MEMORY / "plan.json"), read(prepare.MEMORY / "registration.json")
    base, original = paired["registered"]()
    require(sha((HERE / "registration.json").read_bytes()) == REGISTRATION and
            sha((HERE / "plan.json").read_bytes()) == reg["payload"]["plan.json"] and
            plan["protocol"] == p and reg["expected_rows"] == {".":416}, "changed preregistration")
    inputs = prepare.memory["inputs"](p)
    controlled = p["controlled_payload"]["solvers"]
    require(plan["inputs"] == {PUBLIC:inputs, SLOW:inputs} and
            plan["original_overlay"] == old_reg["archive_sha256"] and
            plan["runtime"] == source["runtime"] == original["runtime"] and
            plan["controller"] == source["controller"] == original["controller"] and
            reg["base_archive_sha256"] == base["archive_sha256"] and reg["base_files"] == old_reg["base_files"] and
            set(plan["binaries"]) == set(controlled) | set(source["binaries"]) and
            len(set(plan["binaries"].values())) == len(plan["binaries"]) and
            all(plan["binaries"][n] == v for n,v in source["binaries"].items()) and
            all(reg["payload"]["bin/"+n] == v for n,v in plan["binaries"].items()), "different roles, programs or runtime")
    expansion = train()
    time_only_expansion = train(time_only=True)
    require(list(map(str, expansion)) == p["historical_expansion"], "historical transfer multipliers changed")
    cloud = read(HERE / "evidence/infrastructure.json")
    old_cloud = read(prepare.MEMORY / "evidence/infrastructure.json")
    require(set(cloud) == set(p["phases"]) and all(len({v[k] for v in [*cloud.values(), *old_cloud.values()]}) == 4
            for k in ("boot_sha256", "instance_id", "boot_disk_id")), "duplicate or missing guests")
    binaries = paired["optional_binaries"](payload, reg, plan) if payload else None
    boots = {}
    for phase in p["phases"]:
        require(cloud[phase]["base_archive_sha256"] == reg["base_archive_sha256"], "wrong runtime archive on guest")
        samples, steal = paired["read_boot"](phase, cloud[phase], plan, reg, binaries, evidence=HERE/"evidence",
                                             registration_commit=FREEZE)
        boots[phase] = dict(**evaluate(p, samples, expansion, time_only_expansion), steal_ticks=steal)
    distinct = {pop:len({plan["binaries"][n] for n in names}) for pop,names in
                [("all",p["problems"][PUBLIC]["solvers"][1:]), ("matched",controlled)]}
    return dict(expansion=list(map(str, expansion)), posthoc_time_only_expansion=list(map(str, time_only_expansion)),
                distinct_held_out_binaries=distinct, boots=boots)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--payload", type=Path)
    args = parser.parse_args()
    result = replay(args.payload)
    if args.verify:
        require(result == read(HERE/"results.json"), "stored results differ")
        print("Verified 832 public HTTP receipts, 224 deadline cells and the historical envelope expansion.")
    else:
        print(json.dumps(result,indent=2))
