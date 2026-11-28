"""Replay two-reference calibration on ordinary edit-distance submissions."""
import argparse
from collections import Counter
from fractions import Fraction
import json
from pathlib import Path
import runpy
from statistics import median

import prepare

HERE = Path(__file__).resolve().parent
paired = runpy.run_path(str(prepare.PAIR / "replay.py"))
read, require, sha = paired["read"], paired["require"], paired["sha"]
FREEZE = "ecc2b106147f097d9f92b11e3c50a6cf16c41a0d"
REGISTRATION = "2f14e82eec4b2a8d2c96c3ebaac41d4744ab1708ba812ed15687abf210cc8325"
PUBLIC, SECONDARY = "edit-distance", "edit-distance-calibration"


def classify(estimate, low, high, limit):
    if estimate * high <= limit:
        return "AC"
    if estimate * low > limit:
        return "TLE"
    return "defer"


def unanimous(verdicts):
    return verdicts[0] if len(set(verdicts)) == 1 else "mixed"


def outcome(native, verdict):
    if verdict in ("mixed", "defer"):
        return verdict
    if native == "mixed":
        return "issued_on_native_mixed"
    return ("correct_" if native == verdict else "wrong_") + verdict


def calibrate(first, second):
    point = Fraction(median(r["native_ns"] for r in first), median(r["estimate_ns"] for r in first))
    first_ratios = [Fraction(r["native_ns"], r["estimate_ns"]) for r in first]
    all_ratios = first_ratios + [Fraction(r["native_ns"], r["estimate_ns"]) for r in second]
    return {"raw": (Fraction(1), Fraction(1)), "point": (point, point),
            "one_reference": (min(first_ratios), max(first_ratios)),
            "two_references": (min(all_ratios), max(all_ratios))}


def evaluate(protocol, samples):
    primary, *solvers = protocol["problems"][PUBLIC]["solvers"]
    secondary, = protocol["problems"][SECONDARY]["solvers"]
    results, totals, by_factor, changes = {}, {}, {}, Counter()
    for size in protocol["sizes"]:
        key = (PUBLIC, size)
        ref_a = samples[key, primary, "before", "ample"]
        ref_b = samples[(SECONDARY, size), secondary, "before", "ample"]
        models = calibrate(ref_a, ref_b)
        case = dict(ranges={m: list(map(str, bounds)) for m, bounds in models.items()},
                    before={primary: ref_a, secondary: ref_b},
                    after={primary:samples[key, primary, "after", "ample"],
                           secondary:samples[(SECONDARY, size), secondary, "after", "ample"]}, held_out={})
        for solver in solvers:
            ample = samples[key, solver, "alternatives", "ample"]
            ns = median(r["native_ns"] for r in ample)
            estimate = median(r["estimate_ns"] for r in ample)
            residual = Fraction(ns, estimate)
            entry = dict(ample_native_ns=ns, ample_raw_ns=estimate, native_per_raw=str(residual),
                         captured={m: a <= residual <= b for m, (a, b) in models.items()}, deadlines={})
            for factor in protocol["factors"]:
                limit = paired["guest"]["deadline"](factor, [r["native_ns"] for r in ref_a], protocol["ample_ms"]) * 1_000_000
                readings = samples[key, solver, "alternatives", factor]
                truth = unanimous(["AC" if r["native_ac"] else "TLE" for r in readings])
                verdicts = {m: unanimous([classify(r["estimate_ns"], *bounds, limit) for r in readings])
                            for m, bounds in models.items()}
                for method, prediction in verdicts.items():
                    result = outcome(truth, prediction)
                    totals.setdefault(method, Counter())[result] += 1
                    by_factor.setdefault(factor, {}).setdefault(method, Counter())[result] += 1
                first, both = verdicts["one_reference"], verdicts["two_references"]
                if first in ("AC", "TLE") and both == "defer":
                    changes[outcome(truth, first) + "_deferred"] += 1
                entry["deadlines"][factor] = dict(limit_ns=limit, native=truth, verdicts=verdicts, samples=readings)
            case["held_out"][solver] = entry
        results[str(size)] = case
    passes = {m: c["correct_AC"] > 0 and c["correct_TLE"] > 0 and not any(
        c[k] for k in ("wrong_AC", "wrong_TLE", "issued_on_native_mixed", "mixed")) for m, c in totals.items()}
    return dict(groups=results, counts=totals, by_factor=by_factor, added_deferrals=changes, passes=passes)


def replay(payload=None):
    reg, plan = read(HERE / "registration.json"), read(HERE / "plan.json")
    source_reg, source_plan = paired["registered"]()
    require(sha((HERE / "registration.json").read_bytes()) == REGISTRATION and
            sha((HERE / "plan.json").read_bytes()) == reg["payload"]["plan.json"] and
            read(HERE / "protocol.json") == plan["protocol"] and reg["expected_rows"] == {".":104},
            "registration changed")
    require(plan["runtime"] == source_plan["runtime"] and plan["controller"] == source_plan["controller"] and
            reg["base_archive_sha256"] == source_reg["archive_sha256"] and
            all(source_reg["payload"][k] == v for k, v in reg["base_files"].items()) and
            set(plan["binaries"]) == prepare.DEFINES.keys() and
            all(reg["payload"]["bin/" + k] == h for k,h in plan["binaries"].items()) and
            plan["source_sha256"] == sha((HERE / "edit.cpp").read_bytes()), "runtime or workload mismatch")
    inputs = prepare.inputs(plan["protocol"])
    require(plan["inputs"] == {PUBLIC: inputs, SECONDARY: inputs}, "input or independent oracle differs")
    binaries = paired["optional_binaries"](payload, reg, plan) if payload else None
    cloud = read(HERE / "evidence/infrastructure.json")
    phases = plan["protocol"]["phases"]
    require(set(phases) == set(cloud) and all(len({v[k] for v in cloud.values()}) == len(phases)
            for k in ("boot_sha256", "instance_id", "boot_disk_id")), "missing or duplicate VM")
    boots = {}
    for phase in phases:
        require(cloud[phase]["base_archive_sha256"] == reg["base_archive_sha256"], "wrong base payload on guest")
        samples, steal = paired["read_boot"](phase, cloud[phase], plan, reg, binaries,
                                             evidence=HERE / "evidence", registration_commit=FREEZE)
        boots[phase] = dict(**evaluate(plan["protocol"], samples), steal_ticks=steal)
    return dict(boots=boots, passes_both={m: all(b["passes"][m] for b in boots.values()) for m in boots[phases[0]]["passes"]})


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--payload", type=Path)
    p.add_argument("--verify", action="store_true")
    args = p.parse_args()
    result = replay(args.payload)
    if args.verify:
        require(result == read(HERE / "results.json"), "published two-reference results differ")
        print("Verified 208 public HTTP requests, four edit-distance executables and 40 deadline cells.")
    else:
        print(json.dumps(result, indent=2))
