"""Score exact input/limit enrollment, genuine WA/TLE boundaries and native controls."""
from collections import Counter

from prepare_dc import HERE, load
from replay_pilot import AC, PHASES, TLE, WA, first_attempt, receipt_route, require
from replay_shared import evaluate, resource_cost
from score_completed import completed_cpu
from time_accuracy import estimate_ns, timing_accuracy


def wrong_output(golden):
    return "".join(f"{int(v) - 1}\n" for v in golden.splitlines())


def receipt(plan, cell, arm, response, stdout, events, *, allow_timeout_prefix):
    key, _, ms, mode = cell
    guarded = (arm == "candidate" and (key in plan["dc_keys"] or key in plan["successor_keys"])
               and ms in plan["inputs"][key]["limits_ms"] and mode in ("correct", "wrong", "wrong-submission"))
    meta = response.get("work_measurement_confirmation")
    is_completed = meta is not None and meta["version"] == 2
    if is_completed:
        require(guarded and meta["measured_verdict"] == (AC if mode == "correct" else WA),
                "unexpected completed CPU recheck or initial verdict")
    actual = wrong_output(plan["inputs"][key]["expected_stdout"]) if mode == "wrong-submission" else None
    row = receipt_route(plan, cell, arm, response, stdout, events, allow_timeout_prefix=allow_timeout_prefix,
                        check_first=completed_cpu if is_completed else first_attempt, solver_stdout=actual)
    if guarded and row["route"] == "direct":
        require(0 < row["final_cpu_ns"] <= ms * 1_000_000, "direct measured completion above nominal CPU")
    row["confirmation"] = ("completed_cpu" if is_completed else "virtual_clock") if meta else None
    row["estimated_time_ns"] = estimate_ns(plan, arm, response)
    return row


def pointer_boundary(rows):
    failures, cells = [], []
    observed = {b: set() for b in PHASES}
    for key in sorted({k[2] for k in rows}):
        cell = {k: v for k, v in rows.items() if k[2] == key}
        require(len(cell) == 6, "missing wrong-submission trials")
        native = Counter(v["native"]["verdict"] for v in cell.values())
        summary = []
        for k, v in sorted(cell.items()):
            n, c = v["native"]["verdict"], v["candidate"]
            route, verdict = c["route"], c["verdict"]
            reason = c["confirmation"]
            if (n not in (WA, TLE) or verdict not in (WA, TLE) or route not in ("direct", "confirmed") or
                    (route == "direct" and (len(native) > 1 or verdict != WA or n != verdict)) or
                    (len(native) == 1 and verdict != n)):
                failures.append([*k, "wrong submission fails stable verdict or mixed-native deferral"])
            if reason == "completed_cpu":
                observed[k[0]].add(verdict)
            summary.append(dict(boot=k[0], rep=k[1], native=n, candidate=verdict, route=route,
                                confirmation=reason, first_cpu_ns=c["first_cpu_ns"],
                                agrees=verdict == n))
        cells.append(dict(input=key, native=dict(native), trials=summary))
    for boot, verdicts in observed.items():
        if verdicts != {WA, TLE}:
            failures.append([boot, "missing measured WA -> native WA or measured WA -> native TLE"])
    return dict(cells=cells, failures=failures, passes=not failures)


def score_routes(plan, pairs):
    keys, cells = plan["dc_keys"], plan["protocol"]["cells"]
    eligible = [c for c in cells if c[0] in keys and c[-1] in ("correct", "wrong")]
    new = {k: v for k, v in pairs.items() if k[2] in keys and k[-1] in ("correct", "wrong")}
    subset = dict(plan, inputs={k: plan["inputs"][k] for k in keys},
                  problem_ids={k: plan["problem_ids"][k] for k in keys}, protocol=dict(plan["protocol"], cells=eligible))
    accuracy = evaluate(subset, new)
    negative_cells = {tuple(c) for c in eligible if c[-1] == "correct" and
                      all(pairs[boot, rep, *c]["native"]["verdict"] == TLE for boot in PHASES for rep in range(3))}
    failures = []
    for boot in PHASES:
        if not any(pairs[boot, rep, *c]["candidate"]["route"] == "confirmed" and
                   pairs[boot, rep, *c]["candidate"]["verdict"] == TLE for c in negative_cells for rep in range(3)):
            failures.append([boot, "no new unanimously native TLE with a verified TLE confirmation"])
    retained = {}
    for key, ms, fast, slow, verdict in plan["retained"]:
        retained[key, fast, ms, "correct"] = ("direct", AC)
        retained[key, fast, ms, "wrong"] = ("direct", WA)
        retained[key, slow, ms, "correct"] = ("confirmed", verdict)
    for key in plan["successor_keys"]:
        retained[key, "block_jumps", 96, "correct"] = ("direct", AC)
        retained[key, "block_jumps", 96, "wrong"] = ("direct", WA)
    wrong_boundary, boot_cost = {}, {}
    excluded = set(map(tuple, plan["excluded"]))
    for k, v in pairs.items():
        cell, c, n = k[2:], v["candidate"], v["native"]
        require(n["route"] == "native", "independent native arm was measured")
        if k in new:
            if cell[-1] == "wrong" and (n["verdict"] != WA or c["verdict"] != WA):
                failures.append([*k, "wrong expected output did not get WA"])
        elif cell in retained:
            route, verdict = retained[cell]
            if (c["route"], c["verdict"]) != (route, verdict) or n["verdict"] != verdict:
                failures.append([*k, "legacy route or verdict changed"])
        elif cell[-1] == "wrong-submission" and cell[2] == 96:
            wrong_boundary[k] = v
        else:
            ample_wrong = cell[-1] == "wrong-submission" and cell[2] == 1000
            require(cell in excluded or ample_wrong, "unregistered scoring category")
            if c["route"] != "native" or (cell[2] == 1000 and
                    any(r["verdict"] != (WA if ample_wrong else AC) for r in (c, n))):
                failures.append([*k, "native-only route or ample completion failed"])
    wrong = pointer_boundary(wrong_boundary)
    for boot in PHASES:
        boot_cost[boot] = {}
        for label, group in (("all", pairs), ("dynamic_connectivity", new), ("incorrect_pointer", wrong_boundary)):
            tested = [v for k, v in group.items() if k[0] == boot]
            cost = resource_cost(tested)
            cost["target_cpu_ns"] = cost["first_cpu_ns"] + cost["candidate_final_cpu_ns"]
            cost["confirmation_reasons"] = dict(Counter(v["candidate"]["confirmation"] for v in tested
                                                       if v["candidate"]["route"] == "confirmed"))
            boot_cost[boot][label] = cost
    return dict(passes=accuracy["passes"] and wrong["passes"] and not failures, accuracy=accuracy,
                wrong_submission=wrong, controls=failures, unanimously_slow=[list(c) for c in sorted(negative_cells)],
                boots=boot_cost)


def score(plan, pairs):
    return dict(score_routes(plan, pairs), timing_accuracy=timing_accuracy(plan, pairs))
