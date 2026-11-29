"""Compare terminal virtual CPU estimates with uncensored, independent native controls."""
from statistics import median


def estimate_ns(plan, arm, response):
    if arm not in plan["models"]:
        return None
    confirmation = response.get("work_measurement_confirmation")
    if confirmation is not None:
        if confirmation["version"] == 1:
            return None  # The charged prefix crossed the deadline before a complete observation.
        if confirmation["version"] != 2 or confirmation["clock"]["model_binding"] != plan["models"][arm]["binding"]:
            raise ValueError("different completion clock")
        counts = confirmation["clock"]["progress"]
        instructions = counts["instructions"]
    else:
        judgment = response.get("work_measurement_judgment")
        if not judgment or judgment["state"] != "complete":
            return None
        measurement = response["work_measurement"]
        instructions = measurement["instructions"]
        counts = measurement["rep_breakdown"]

    policy = plan["models"][arm]["policy"]
    if policy["method"] != "weighted-work-nanoseconds-v1":
        raise ValueError("unexpected qualified time model")
    total = (instructions * policy["instruction_ns_numerator"]
             + (counts["movs_bytes"] + counts["stos_bytes"]) * policy["rep_byte_ns_numerator"])
    denominator = policy["ns_denominator"]
    estimate = (total + denominator - 1) // denominator
    if confirmation is None:
        execution_ns = response["work_measurement_execution"]["time_estimate"]["nanoseconds"]
        # The judge returns WA on a mismatch before filling its optional estimate field.
        reported = judgment.get("estimated_time_ns")
        if (execution_ns != estimate or (reported is not None and reported != estimate)
                or (judgment["verdict"] == "Accepted" and reported is None)):
            raise ValueError("terminal estimate differs from its work counters")
    return estimate


def timing_accuracy(plan, pairs):
    result = {}
    for phase in ("primary", "repeat"):
        cells = []
        totals = dict(within_20_percent=0, outside_20_percent=0,
                      known_over_20_percent_from_crossings=0, unresolved=0)
        for key in plan["dc_keys"]:
            limits = sorted(plan["inputs"][key]["limits_ms"])
            for solver in plan["dc_solvers"]:
                native = [pairs[phase, i, key, solver, 1000, "off-limit"]["native"] for i in range(3)]
                cpu = [r["final_cpu_ns"] for r in native if r["verdict"] == "Accepted"]
                ref = median(cpu) if len(cpu) == 3 else None
                if ref is not None and ref <= 0:
                    raise ValueError("missing independent native CPU")
                bands = {}
                for ms in limits:
                    observed = [pairs[phase, i, key, solver, ms, "correct"]["candidate"] for i in range(3)]
                    values = [r["estimated_time_ns"] for r in observed if r["estimated_time_ns"] is not None]
                    crossings = sum(r["confirmation"] == "virtual_clock" for r in observed)
                    info = dict(terminal_estimates_ns=values, virtual_crossings=crossings,
                                missing=3-len(values)-crossings)
                    classification = "unresolved"
                    if len(values) == 3 and ref is not None:
                        prediction = median(values)
                        info.update(median_estimate_ns=prediction, signed_error_percent=100*(prediction-ref)/ref)
                        classification = "within_20_percent" if 5*abs(prediction-ref) <= ref else "outside_20_percent"
                    elif crossings == 3 and ref is not None:
                        # The final virtual cost would exceed the nominal budget on every observed path.
                        info["strict_lower_bound_ns"] = ms * 1_000_000
                        if 5 * info["strict_lower_bound_ns"] >= 6 * ref:
                            classification = "known_over_20_percent_from_crossings"
                    info["classification"] = classification
                    bands[str(ms)] = info
                # Count each executable/input once per boot using the loosest registered deadline.
                totals[bands[str(limits[-1])]["classification"]] += 1
                cells.append(dict(input=key, solver=solver, ample_native_cpu_ns=cpu,
                                  native_median_ns=ref, limits=bands))
        result[phase] = dict(cells=cells, largest_limit_counts=totals)
    return result
