"""Replay the frozen selective timing rule against complete and bounded public judge requests."""
import argparse
from collections import Counter
from fractions import Fraction
import json
from pathlib import Path
import runpy
from statistics import median

import prepare

HERE = Path(__file__).resolve().parent
PAIRED = HERE.parent / "gce-v13-paired-reference"
paired = runpy.run_path(str(PAIRED / "replay.py"))
require, read, sha = paired["require"], paired["read"], paired["sha"]
FREEZE = "20660d2e2e6bd9dba1a79f8a4d70fbcdd735b233"
REGISTRATION_HASH = "818e3c2e9b8fe8648cca57a55b92493aab68965a8cadcd9e277ca0f8a64df2f5"


def training_bounds(prior):
    ratios = [Fraction(case["ample_native_ns"], case["ample_estimate_ns"]) / Fraction(group["calibration"])
              for boot in prior["boots"].values() for group in boot["groups"].values() for case in group["cases"].values()]
    require(len(ratios) == 16 and min(ratios) > 0, "incomplete source calibration")
    return min(ratios), max(ratios)


def decision(score, limit, lower, upper):
    if score * upper <= limit:
        return "AC"
    if score * lower > limit:
        return "TLE"
    return "defer"


def unanimous(values):
    return values[0] if len(set(values)) == 1 else "mixed"


def evaluate(plan, samples, bounds):
    groups, totals = {}, Counter()
    outcomes = {model: Counter() for model in ("raw", "scaled", "interval")}
    protocol = plan["protocol"]
    for problem, size in paired["guest"]["cases"](plan):
        ref, alt = protocol["problems"][problem]["solvers"]
        key = (problem, size)
        before = samples[key, ref, "before", "ample"]
        ref_times = [r["native_ns"] for r in before]
        scale = Fraction(median(ref_times), median(r["estimate_ns"] for r in before))
        ample = samples[key, alt, "alternatives", "ample"]
        native = median(r["native_ns"] for r in ample)
        estimate = median(r["estimate_ns"] for r in ample)
        residual = native / (estimate * scale)
        group = dict(scale=str(scale), reference_native_ns=median(ref_times), ample_native_ns=native,
                     ample_raw_ns=estimate, native_over_scaled=str(residual),
                     inside_training_range=bounds[0] <= residual <= bounds[1], limits={})
        for factor in protocol["factors"]:
            limit = paired["guest"]["deadline"](factor, ref_times, protocol["ample_ms"]) * 1_000_000
            repeats = []
            for r in samples[key, alt, "alternatives", factor]:
                score = r["estimate_ns"] * scale
                repeats.append(dict(native="AC" if r["native_ac"] else "TLE", native_ns=r["native_ns"],
                                    raw="AC" if r["estimate_ns"] <= limit else "TLE",
                                    scaled="AC" if score <= limit else "TLE",
                                    interval=decision(score, limit, *bounds), raw_ns=r["estimate_ns"]))
            cells = {k: unanimous([v[k] for v in repeats]) for k in ["native", *outcomes]}
            truth = cells["native"]
            for model, counts in outcomes.items():
                pred = cells[model]
                if pred in ("defer", "mixed"):
                    counts[pred] += 1
                elif truth == "mixed":
                    counts["issued_on_native_mixed"] += 1
                else:
                    counts[("correct_" if pred == truth else "incorrect_") + pred] += 1
            if truth != "mixed" and cells["scaled"] in ("AC", "TLE") and cells["scaled"] != truth:
                if cells["interval"] == "defer":
                    totals["wrong_scaled_cells_deferred"] += 1
            if truth != "mixed" and cells["interval"] in ("AC", "TLE") and cells["interval"] != truth and cells["scaled"] == truth:
                totals["new_wrong_cells"] += 1
            group["limits"][factor] = dict(deadline_ns=limit, verdicts=cells, repeats=repeats)
        groups[problem] = group
    counts = outcomes["interval"]
    passed = sum(counts[k] for k in ("incorrect_AC", "incorrect_TLE", "mixed", "issued_on_native_mixed")) == 0 and (
        counts["correct_AC"] + counts["correct_TLE"] > 0)
    return dict(groups=groups, outcomes=outcomes, wrong_scaled_cells_deferred=totals["wrong_scaled_cells_deferred"],
                new_wrong_cells=totals["new_wrong_cells"], covers_both=bool(counts["correct_AC"] and counts["correct_TLE"]),
                passes=passed)


def replay(payload=None):
    reg = read(HERE / "registration.json")
    plan = read(HERE / "plan.json")
    require(sha((HERE / "registration.json").read_bytes()) == REGISTRATION_HASH and
            sha((HERE / "plan.json").read_bytes()) == reg["payload"]["plan.json"] and
            plan["protocol"] == read(HERE / "protocol.json") and reg["expected_rows"] == {".": 52},
            "different registration or schedule")
    source = read(PAIRED / "registration.json")
    require(reg["base_archive_sha256"] == source["archive_sha256"] and reg["coin_overlay_sha256"] == prepare.COIN_OVERLAY and
            all(reg["base_files"][f] == source["payload"][f] for f in reg["base_files"]) and
            plan["binaries"] == prepare.ELFS and all(reg["payload"]["bin/" + k] == h for k, h in prepare.ELFS.items()),
            "different worker or coin executables")
    for name, problem in plan["protocol"]["problems"].items():
        for size in plan["protocol"]["sizes"]:
            require(plan["inputs"][name][str(size)] == prepare.coin_input(size, problem["base"]), "wrong input or oracle")
    prior = paired["replay"]()
    bounds = training_bounds(prior)
    require(tuple(map(str, bounds)) == (plan["protocol"]["lower"], plan["protocol"]["upper"]), "training bounds changed")
    cloud = read(HERE / "evidence/infrastructure.json")
    phases = plan["protocol"]["phases"]
    require(set(phases) == set(cloud) and all(len({c[k] for c in cloud.values()}) == len(phases)
            for k in ("boot_sha256", "instance_id", "boot_disk_id")), "guests must be independent")
    binaries = paired["optional_binaries"](payload, reg, plan) if payload else None
    boots = {}
    for phase in phases:
        host = cloud[phase]
        require(host["base_archive_sha256"] == reg["base_archive_sha256"], "different base transferred")
        samples, steal = paired["read_boot"](phase, host, plan, reg, binaries, evidence=HERE / "evidence",
                                             registration_commit=FREEZE)
        boots[phase] = dict(**evaluate(plan, samples, bounds), steal_ticks=steal)
    return dict(bounds=list(map(str, bounds)), boots=boots, passes_both=all(b["passes"] for b in boots.values()))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--verify", action="store_true")
    p.add_argument("--payload", type=Path)
    args = p.parse_args()
    result = replay(args.payload)
    if args.verify:
        require(result == read(HERE / "results.json"), "published interval results differ")
        print("Verified 16 training pairs and 104 prospective public HTTP requests.")
    else:
        print(json.dumps(result, indent=2))
