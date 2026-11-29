"""Fit a single offline work price and test it on separate ordinary submissions."""
from collections import Counter
from fractions import Fraction
import hashlib
import json
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
PRIOR = HERE.parent / "gce-v13-dynamic-connectivity"
BOOTS = ("primary", "repeat")
NOMINAL = 64_000_000


def work_units(response):
    meta = response.get("work_measurement_confirmation")
    if meta is not None:
        if meta["version"] != 2:
            return None
        progress = meta["clock"]["progress"]
        return progress["instructions"] + progress["movs_bytes"] + progress["stos_bytes"]
    judgment = response.get("work_measurement_judgment")
    if not judgment or judgment["state"] != "complete":
        return None
    measured = response["work_measurement"]
    rep = measured["rep_breakdown"]
    return measured["instructions"] + rep["movs_bytes"] + rep["stos_bytes"]


def fit(timing, policy):
    price = policy["instruction_ns_numerator"]
    if policy["method"] != "weighted-work-nanoseconds-v1" or price != policy["rep_byte_ns_numerator"]:
        raise ValueError("this comparison requires the registered equal instruction and REP price")
    observations = []
    for boot in BOOTS:
        for cell in timing[boot]["cells"]:
            values = cell["limits"]["64"]["terminal_estimates_ns"]
            native = cell["ample_native_cpu_ns"]
            if len(values) == len(native) == 3:
                observations.append(dict(boot=boot, input=cell["input"], solver=cell["solver"],
                                         estimate_ns=median(values), native_ns=median(native)))
    if not observations:
        raise ValueError("no complete calibration pairs")
    ratios = [Fraction(r["estimate_ns"], r["native_ns"]) for r in observations]
    # Balance the largest positive and negative relative errors at the observed extremes.
    multiplier = 2 / (min(ratios) + max(ratios))
    rounded = int(price * multiplier + Fraction(1, 2))
    return dict(original_numerator=price, revised_numerator=max(1, rounded), denominator=policy["ns_denominator"],
                minimax_scale=[multiplier.numerator, multiplier.denominator], observations=observations)


def verify_calibration(plan):
    spec = json.loads((HERE / "calibration.json").read_bytes())
    for boot, expected in spec["source_evidence"].items():
        raw = (PRIOR / "evidence" / (boot + ".tar.gz")).read_bytes()
        if hashlib.sha256(raw).hexdigest() != expected:
            raise ValueError("different calibration boot")
    timing = json.loads((PRIOR / "results.json").read_bytes())["timing_accuracy"]
    candidate = fit(timing, plan["models"]["candidate"]["policy"])
    if candidate != spec["fit"]:
        raise ValueError("registered calibration does not reproduce")
    return candidate


def ceil_ns(units, price, denominator):
    return (units * price + denominator - 1) // denominator


def summary(cells, name):
    errors = []
    routes = Counter()
    for cell in cells:
        if name in cell:
            reference = cell["native_median_ns"]
            errors.append(Fraction(abs(cell[name]["median_ns"] - reference), reference))
            routes[cell[name]["deadline_comparison"]] += 1
    return dict(total_pairs=len(cells), complete_pairs=len(errors),
                within_20_percent=sum(e <= Fraction(1, 5) for e in errors),
                median_absolute_error_percent=float(100 * median(errors)) if errors else None,
                worst_absolute_error_percent=float(100 * max(errors)) if errors else None,
                deadline_comparisons=dict(routes))


def deadline_comparison(predictions, observed):
    if len(observed) != 1:
        return "mixed_native"
    if min(predictions) <= NOMINAL < max(predictions):
        return "mixed_virtual"
    if (max(predictions) <= NOMINAL) == (observed == {"Accepted"}):
        return "agrees"
    return "false_pass" if max(predictions) <= NOMINAL else "false_timeout"


def evaluate(plan, pairs):
    calibrated = verify_calibration(plan)
    result = {}
    for boot in BOOTS:
        cells = []
        for key in plan["dc_keys"]:
            for solver in plan["dc_solvers"]:
                full = [pairs[boot, i, key, solver, 4000, "full-clock"] for i in range(3)]
                native = [p["native"]["final_cpu_ns"] for p in full if p["native"]["verdict"] == "Accepted"]
                units = [p["candidate"]["work_units"] for p in full if p["candidate"]["work_units"] is not None]
                cell = dict(input=key, solver=solver, ample_native_cpu_ns=native, complete_work_units=units,
                            new_graph=key == plan["holdout_key"], new_solver=solver in plan["new_solvers"])
                cells.append(cell)
                if len(native) != 3 or len(units) != 3:
                    continue
                ref = median(native)
                if ref <= 0:
                    raise ValueError("nonpositive ample native CPU")
                cell["native_median_ns"] = ref
                observed = {pairs[b, i, key, solver, 64, "correct"]["native"]["verdict"]
                            for b in BOOTS for i in range(3)}
                if not observed <= {"Accepted", "Time Limit Exceeded"}:
                    raise ValueError("unexpected correct submission verdict")
                for name, price in (("original", calibrated["original_numerator"]),
                                    ("revised", calibrated["revised_numerator"])):
                    ns = [ceil_ns(n, price, calibrated["denominator"]) for n in units]
                    if name == "original" and ns != [p["candidate"]["estimated_time_ns"] for p in full]:
                        raise ValueError("registered price does not reproduce the probe estimates")
                    prediction = median(ns)
                    cell[name] = dict(median_ns=prediction, signed_error_percent=100*(prediction-ref)/ref,
                                      deadline_comparison=deadline_comparison(ns, observed))
        groups = {"known": [c for c in cells if not (c["new_graph"] or c["new_solver"])],
                  "held_out": [c for c in cells if c["new_graph"] or c["new_solver"]],
                  "new_graph": [c for c in cells if c["new_graph"]],
                  "new_solver": [c for c in cells if c["new_solver"]]}
        reports = {k: {p: summary(v, p) for p in ("original", "revised")} for k, v in groups.items()}
        original, revised = (reports["held_out"][p] for p in ("original", "revised"))
        improves = (revised["total_pairs"] > 0 and revised["complete_pairs"] == revised["total_pairs"] and
                    revised["median_absolute_error_percent"] < original["median_absolute_error_percent"] and
                    revised["within_20_percent"] > original["within_20_percent"])
        result[boot] = dict(cells=cells, groups=reports, held_out_improves=improves)
    return dict(passes_accuracy_test=all(v["held_out_improves"] for v in result.values()), boots=result)
