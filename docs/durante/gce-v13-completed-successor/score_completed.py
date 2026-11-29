"""Check completed-CPU provenance, preserved legacy routes and ordinary admission gates."""
from collections import Counter
from statistics import median

from prepare_completed import HERE, load
from replay_pilot import AC, PHASES, TLE, WA, first_attempt, receipt_route, require
from replay_shared import evaluate, resource_cost


def completed_cpu(meta, model, ms, raw_ms):
    raw = meta["raw_cpu_time_ns"]
    nominal = ms * 1_000_000
    require(meta["version"] == 2 and meta["reason"] == "completed_cpu_exceeds_nominal"
            and meta["termination_source"] == "stdout" and meta["measured_verdict"] in (AC, WA)
            and meta["nominal_time_ns"] == nominal and type(raw) is int and nominal < raw <= raw_ms * 1_000_000,
            "invalid completed-CPU confirmation receipt")
    clock = meta["clock"]
    require(clock["version"] == 1 and clock["state"] == "observed" and
            clock["model_binding"] == model["binding"] and clock["budget"] == nominal and
            clock["metric"] == "model_weighted_nanoseconds_v1", "wrong completed measurement clock")
    progress = clock["progress"]
    counts = [progress[k] for k in ("instructions", "movs_bytes", "stos_bytes")]
    require(all(type(n) is int and 0 <= n < 2**64 for n in counts) and counts[0] > 0 and
            progress.get("overflow_mask", 0) == 0, "invalid completed execution counters")
    policy = model["policy"]
    cost = counts[0] * policy["instruction_ns_numerator"] + sum(counts[1:]) * policy["rep_byte_ns_numerator"]
    require(cost <= nominal * policy["ns_denominator"], "completed confirmation crossed virtual budget")
    return raw


def receipt(plan, cell, arm, response, stdout, events, *, allow_timeout_prefix):
    key, _, ms, mode = cell
    guarded = arm == "candidate" and key in plan["successor_keys"] and ms == 96 and mode in ("correct", "wrong")
    meta = response.get("work_measurement_confirmation")
    is_completed = meta is not None and meta["version"] == 2
    if is_completed:
        require(guarded and meta["measured_verdict"] == (WA if mode == "wrong" else AC),
                "unexpected completed guard or first verdict")
    row = receipt_route(plan, cell, arm, response, stdout, events, allow_timeout_prefix=allow_timeout_prefix,
                        check_first=completed_cpu if is_completed else first_attempt)
    if guarded and row["route"] == "direct":
        require(0 < row["final_cpu_ns"] <= ms * 1_000_000, "over-limit measured completion was issued directly")
    if row["route"] == "direct" and row["verdict"] == AC:
        row["estimated_time_ns"] = response["work_measurement_judgment"]["estimated_time_ns"]
        measured = response["work_measurement"]
        row["work_counters"] = dict(instructions=measured["instructions"],
                                    movs_bytes=measured["rep_breakdown"]["movs_bytes"],
                                    stos_bytes=measured["rep_breakdown"]["stos_bytes"])
    row["confirmation"] = ("completed_cpu" if is_completed else "virtual_clock") if meta else None
    return row


def score(plan, triples):
    arms = ("baseline", "candidate")
    keys = set(plan["successor_keys"])
    cells = plan["protocol"]["cells"]
    require(set(triples) == {(phase, rep, *c) for phase in PHASES for rep in range(3) for c in cells} and
            all(set(v) == {"native", *arms} and v["native"]["route"] == "native" for v in triples.values()),
            "missing ordinary three-arm observations")
    submitted = [c for c in cells if c[0] in keys and c[3] in ("correct", "wrong")]
    enrolled = {k: v for k, v in triples.items() if k[2] in keys and k[5] in ("correct", "wrong")}
    subset = dict(plan, inputs={k: plan["inputs"][k] for k in plan["successor_keys"]},
                  problem_ids={k: plan["problem_ids"][k] for k in plan["successor_keys"]},
                  protocol=dict(plan["protocol"], cells=submitted))
    def pair(v, arm):
        return {"native": v["native"], "candidate": v[arm]}
    accuracy = {arm: evaluate(subset, {k: pair(v, arm) for k, v in enrolled.items()}) for arm in arms}
    failures = []
    fixed = []
    for k, v in enrolled.items():
        if k[-1] == "wrong" and any(v[a]["verdict"] != WA for a in ("native", "candidate")):
            failures.append(dict(cell=list(k), reason="wrong expected output did not get WA"))
        if k[2:] == ("permuted", "pointer", 96, "correct"):
            matches = ((v["baseline"]["route"], v["baseline"]["verdict"]) == ("direct", AC)
                       and v["native"]["verdict"] == TLE
                       and (v["candidate"]["confirmation"], v["candidate"]["verdict"]) == ("completed_cpu", TLE))
            fixed.append(dict(phase=k[0], rep=k[1], reproduced_and_corrected=matches,
                              first_cpu_ns=v["candidate"]["first_cpu_ns"]))
    require(len(fixed) == 6, "missing original failing calls")
    expected = {}
    for key, ms, fast, slow, verdict in plan["retained"]:
        expected[key, fast, ms, "correct"] = ("direct", AC)
        expected[key, fast, ms, "wrong"] = ("direct", WA)
        expected[key, slow, ms, "correct"] = ("confirmed", verdict)
    for k, v in triples.items():
        cell = k[2:]
        if cell in expected:
            route, verdict = expected[cell]
            if v["native"]["verdict"] != verdict or any((v[a]["route"], v[a]["verdict"]) != (route, verdict) for a in arms):
                failures.append(dict(cell=list(k), reason="legacy route or verdict changed"))
        elif k not in enrolled:
            if any(v[a]["route"] != "native" for a in arms):
                failures.append(dict(cell=list(k), reason="excluded request was measured"))
    for c in map(tuple, plan["excluded"]):
        vals = [v for k, v in triples.items() if k[2:] == c]
        native = {v["native"]["verdict"] for v in vals}
        if c[2] == 1000 or c[-1] != "off-limit" or len(native) == 1:
            wanted = {AC} if c[2] == 1000 or c[-1] != "off-limit" else native
            if any(v[a]["verdict"] not in wanted for v in vals for a in ("native", *arms)):
                failures.append(dict(cell=list(c), reason="excluded native-only verdict mismatch"))
    def costs(rows):
        result = {}
        for arm in arms:
            p = [pair(row, arm) for row in rows]
            r = resource_cost(p)
            r["target_cpu_ns"] = r["first_cpu_ns"] + r["candidate_final_cpu_ns"]
            r["confirmation_reasons"] = dict(Counter(v[arm]["confirmation"] for v in rows if v[arm]["confirmation"]))
            result[arm] = r
        return result
    boots = {}
    for phase in PHASES:
        boots[phase] = dict(all=costs([v for k,v in triples.items() if k[0] == phase]),
                            successor=costs([v for k,v in enrolled.items() if k[0] == phase]),
                            by_input={key: costs([v for k,v in enrolled.items() if k[0] == phase and k[2] == key])
                                      for key in plan["successor_keys"]})
    pointer = {}
    weighting_bounds = {}
    for phase in PHASES:
        per_layout = {}
        for key in plan["successor_keys"]:
            ample = [triples[phase, rep, key, "pointer", 1000, "off-limit"]["native"] for rep in range(3)]
            nominal = [triples[phase, rep, key, "pointer", 96, "correct"]["baseline"] for rep in range(3)]
            raw_cpu = [r["final_cpu_ns"] for r in ample if r["verdict"] == AC]
            estimates = [r["estimated_time_ns"] for r in nominal if r["route"] == "direct" and r["verdict"] == AC]
            complete = [r["work_counters"] for r in nominal if r["route"] == "direct" and r["verdict"] == AC]
            per_layout[key] = dict(native_ample_cpu_ns=raw_cpu, measured_estimates_ns=estimates,
                                   completed_counter_ranges={k: [min(x[k] for x in complete), max(x[k] for x in complete)]
                                                             for k in complete[0]} if len(complete) == 3 else None,
                                   native_median_ns=median(raw_cpu) if len(raw_cpu) == 3 else None,
                                   model_median_ns=median(estimates) if len(estimates) == 3 else None)
        for item in per_layout.values():
            cpu, prediction = item["native_median_ns"], item["model_median_ns"]
            reference = per_layout["linear"]["native_median_ns"]
            item["native_over_ordered"] = cpu / reference if cpu and reference else None
            item["native_over_estimate"] = cpu / prediction if cpu and prediction else None
        ordered, permuted = per_layout["linear"], per_layout["permuted"]
        bounds = None
        if (len(ordered["native_ample_cpu_ns"]) == len(permuted["native_ample_cpu_ns"]) == 3 and
                ordered["completed_counter_ranges"] and permuted["completed_counter_ranges"]):
            componentwise = all(permuted["completed_counter_ranges"][k][1] <= span[0]
                                for k, span in ordered["completed_counter_ranges"].items())
            low = min(permuted["native_ample_cpu_ns"])
            high = max(ordered["native_ample_cpu_ns"])
            bounds = dict(permuted_counters_never_larger=componentwise, fastest_permuted_ns=low,
                          slowest_ordered_ns=high, minimum_native_ratio=low / high,
                          nonnegative_weight_relative_error_floor=(low - high) / (low + high)
                          if componentwise and low > high else None)
        weighting_bounds[phase] = bounds
        pointer[phase] = per_layout
    return dict(passes=accuracy["candidate"]["passes"] and all(r["reproduced_and_corrected"] for r in fixed)
                and not failures, accuracy=accuracy, original_counterexample=fixed, control_failures=failures, boots=boots, ample_pointer=pointer, pointer_weighting_bound=weighting_bounds)
