"""Compare two frozen v13 intervals at predeclared closer deadlines on actual judge receipts."""
import argparse
from collections import Counter
from fractions import Fraction
import json
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent
INTERVAL = HERE.parent / "gce-v13-coin-interval"
sys.path.insert(0, str(INTERVAL))
prior = runpy.run_path(str(INTERVAL / "replay.py"))
paired, prepare = prior["paired"], prior["prepare"]
require, read, sha = prior["require"], prior["read"], prior["sha"]
FREEZE = "12d251fe5081318d3e49ce3e0acf49f53ef3a8b6"
REGISTRATION_HASH = "e0570dcd06aba4d2317886db4ed8f3e66c2c7920608915e71172f78aa4ca554e"


def bounds_from_training(result):
    original = tuple(Fraction(x) for x in result["bounds"])
    residuals = [Fraction(group["native_over_scaled"]) for boot in result["boots"].values()
                 for group in boot["groups"].values()]
    require(len(residuals) == 4 and min(residuals) > 0, "incomplete coin training set")
    return {"original": original, "expanded": (original[0], max(original[1], *residuals))}


def score_cells(cells, model):
    counts = Counter()
    for cell in cells:
        prediction = cell[model]
        if prediction == "defer":
            counts["deferred"] += 1
        elif prediction == "mixed":
            counts["mixed_predictions"] += 1
        else:
            counts["issued_" + prediction] += 1
            if cell["native"] == "mixed":
                counts["issued_on_native_mixed"] += 1
            elif cell["native"] != prediction:
                counts["incorrect_" + prediction] += 1
    return dict(cells=len(cells), issued=counts["issued_AC"] + counts["issued_TLE"], **counts)


def summarize(plan, samples, bounds):
    models = {k: prior["evaluate"](plan, samples, value) for k, value in bounds.items()}
    cases, cells = {}, []
    for problem, group in models["original"]["groups"].items():
        enlarged = models["expanded"]["groups"][problem]
        cases[problem] = dict(reference_native_ns=group["reference_native_ns"], ample_native_ns=group["ample_native_ns"],
                              ample_native_over_adjusted=group["native_over_scaled"], inside_expanded=enlarged["inside_training_range"])
        for factor, old in group["limits"].items():
            new = enlarged["limits"][factor]
            outcomes = old["verdicts"]
            cells.append(dict(problem=problem, factor=factor, deadline_ns=old["deadline_ns"],
                              native=outcomes["native"], native_repeats=[r["native"] for r in old["repeats"]],
                              native_cpu_ns=[r["native_ns"] for r in old["repeats"]],
                              raw=outcomes["raw"], scaled=outcomes["scaled"],
                              original=outcomes["interval"], expanded=new["verdicts"]["interval"]))
    filters = {"all": cells,
               "repeated_base17": [c for c in cells if c["problem"] == "base17-coins"],
               "held_out_base5_base11": [c for c in cells if c["problem"] != "base17-coins"],
               "intermediate": [c for c in cells if Fraction(c["factor"]) < 3],
               "loose": [c for c in cells if Fraction(c["factor"]) >= 3]}
    subsets = {k: {model: score_cells(v, model) for model in bounds} for k, v in filters.items()}
    return dict(cases=cases, cells=cells, subsets=subsets, passes={k: v["passes"] for k, v in models.items()})


def replay(payload=None):
    reg, plan = read(HERE / "registration.json"), read(HERE / "plan.json")
    protocol = read(HERE / "protocol.json")
    require(sha((HERE / "registration.json").read_bytes()) == REGISTRATION_HASH and
            sha((HERE / "plan.json").read_bytes()) == reg["payload"]["plan.json"] and plan["protocol"] == protocol and
            reg["expected_rows"] == {".": 78}, "different registered protocol or overlay")
    base = read(prior["PAIRED"] / "registration.json")
    require(reg["base_archive_sha256"] == base["archive_sha256"] and reg["coin_overlay_sha256"] == prepare.COIN_OVERLAY
            and all(reg["base_files"][k] == base["payload"][k] for k in reg["base_files"]) and
            plan["binaries"] == prepare.ELFS and all(reg["payload"]["bin/" + k] == h for k, h in prepare.ELFS.items()),
            "different guest or solvers")
    for name, problem in protocol["problems"].items():
        for size in protocol["sizes"]:
            require(plan["inputs"][name][str(size)] == prepare.coin_input(size, problem["base"]), "different coin case")
    bounds = bounds_from_training(prior["replay"]())
    require(tuple(map(str, bounds["original"])) == (protocol["lower"], protocol["upper"]) and
            str(bounds["expanded"][1]) == protocol["expanded_upper"], "out-of-sample training endpoints changed")
    archives = read(HERE / "evidence/infrastructure.json")
    phases = protocol["phases"]
    require(set(archives) == set(phases) and all(len({v[k] for v in archives.values()}) == len(phases)
            for k in ("boot_sha256", "instance_id", "boot_disk_id")), "duplicate or missing guest")
    binaries = paired["optional_binaries"](payload, reg, plan) if payload else None
    boots = {}
    for phase in phases:
        require(archives[phase]["base_archive_sha256"] == reg["base_archive_sha256"], "different base on guest")
        samples, steal = paired["read_boot"](phase, archives[phase], plan, reg, binaries, evidence=HERE / "evidence",
                                             registration_commit=FREEZE)
        boots[phase] = dict(**summarize(plan, samples, bounds), steal_ticks=steal)
    return dict(bounds={k: list(map(str, v)) for k, v in bounds.items()}, boots=boots,
                passes_both={m: all(boot["passes"][m] for boot in boots.values()) for m in bounds})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--payload", type=Path, help="also reconstruct submitted HTTP request hashes from their ELFs")
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    result = replay(args.payload)
    if args.verify:
        require(result == read(HERE / "results.json"), "published midpoint results differ")
        print("Verified 156 new HTTP requests at 30 guest/input/deadline cells and both frozen intervals.")
    else:
        print(json.dumps(result, indent=2))
