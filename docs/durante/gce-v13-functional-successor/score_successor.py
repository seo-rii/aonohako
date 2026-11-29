"""Apply the registered successor accuracy gates and replay positive and negative controls."""
from collections import Counter
from statistics import median

from prepare_successor import HERE, load
from replay_shared import AC, PHASES, WA, evaluate, require, resource_cost


def score(plan, pairs):
    spec = load(HERE / "protocol.json")
    cells = plan["protocol"]["cells"]
    expected = {(boot, rep, *cell) for boot in PHASES for rep in range(3) for cell in cells}
    require(set(pairs) == expected and all(set(p) == {"native", "candidate"} and
            p["native"]["route"] == "native" for p in pairs.values()), "different ordinary request or native arm")
    new = [c for c in cells if c[0] in spec["keys"] and c[3] in ("correct", "wrong")]
    groups = {k: plan["inputs"][k] for k in spec["keys"]}
    rows = {k: p for k, p in pairs.items() if k[2] in groups and k[-1] in ("correct", "wrong")}
    registered = dict(plan, inputs=groups, protocol=dict(plan["protocol"], cells=new))
    result = evaluate(registered, rows)
    del result["swapped_id_failures"]
    for case in result["cases"]:
        key, ms = case["input"], case["limit_ms"]
        wrong = [p for k, p in rows.items() if k[2] == key and k[4:] == (ms, "wrong")]
        if len(wrong) != 6 or any(r["verdict"] != WA for p in wrong for r in p.values()):
            case["failures"].append("wrong expected answer did not receive WA on all six pairs")
            case["passes"] = False
            result["passes"] = False
    controls = {}
    for key, ms, fast, slow, slow_verdict in spec["legacy_controls"]:
        controls[key, fast, ms, "correct"] = ("direct", AC)
        controls[key, fast, ms, "wrong"] = ("direct", WA)
        controls[key, slow, ms, "correct"] = ("confirmed", slow_verdict)
    controls.update({tuple(c): ("native", AC) for c in spec["routing_controls"]})
    require(len(controls) == 26 and set(controls) == {k[2:] for k in pairs if k not in rows},
            "changed legacy or excluded control panel")
    failures = []
    for key, p in pairs.items():
        cell = key[2:]
        if cell in controls:
            route, verdict = controls[cell]
            if (p["candidate"]["route"], p["candidate"]["verdict"], p["native"]["verdict"]) != (route, verdict, verdict):
                failures.append(dict(boot=key[0], rep=key[1], cell=list(cell), candidate=p["candidate"], native=p["native"]))
    result["controls"] = dict(pairs_per_boot=len(controls) * 3, failures=failures)
    result["passes"] = result["passes"] and not failures
    result["all_boots"] = {phase: resource_cost([p for k, p in pairs.items() if k[0] == phase]) for phase in PHASES}
    return result


def layout_comparison(solvers, pairs, counters):
    """Compare uncensored CPU and completed work at the common 96 ms deadline."""
    result = {}
    for solver in solvers:
        layouts = {}
        for key in ("linear", "permuted"):
            samples = [p for (_, _, study_key, name, ms, mode), p in pairs.items()
                       if (study_key, name, ms, mode) == (key, solver, 96, "correct")]
            require(len(samples) == 6, "incomplete 96 ms solver comparison")
            completed = [p["native"]["final_cpu_ns"] for p in samples if p["native"]["verdict"] == AC]
            direct = [row for row in counters if row["input"] == key and row["solver"] == solver and
                      row["limit_ms"] == 96 and row["observation"] == "complete"]
            layouts[key] = dict(native_outcomes=dict(Counter(p["native"]["verdict"] for p in samples)),
                                candidate_routes=dict(Counter(p["candidate"]["route"] for p in samples)),
                                completed_native_median_ns=median(completed) if len(completed) == 6 else None,
                                completed_work_median=direct[0]["median_instruction_plus_rep"]
                                if len(direct) == 1 and direct[0]["trials"] == 6 else None)
        for field, label in (("completed_native_median_ns", "permuted_over_linear_native_cpu"),
                             ("completed_work_median", "permuted_over_linear_work")):
            a, b = layouts["linear"][field], layouts["permuted"][field]
            layouts[label] = b / a if a and b else None
        result[solver] = layouts
    return result
