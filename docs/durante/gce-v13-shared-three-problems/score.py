"""Apply the joint public-verdict and native-routing gates to the frozen seven cases."""
from collections import Counter
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "gce-v13-shared-graph-edit"))
from replay_shared import AC, PHASES, WA, evaluate, require, resource_cost


SCOPES = {
    "20011": ("shortest-paths-pilot", (22,)),
    "26003": ("shortest-paths-pilot", (116,)),
    "2879": ("edit-distance-shared-pilot", (21, 33, 66)),
    "2130071": ("minimum-coins-pilot", (14,)),
    "3610093": ("minimum-coins-pilot", (48,)),
}
CONTROL_IDS = {"swap-graph": "shortest-paths-pilot", "swap-edit": "edit-distance-shared-pilot",
               "swap-coins": "minimum-coins-pilot", "unregistered": "unregistered-shared-pilot"}


def score(plan, pairs):
    proto = plan["protocol"]
    require(plan["control_problem_ids"] == CONTROL_IDS and set(plan["inputs"]) == set(SCOPES)
            and plan["problem_ids"] == {key: problem for key, (problem, _) in SCOPES.items()}
            and all(tuple(plan["inputs"][key]["limits_ms"]) == limits for key, (_, limits) in SCOPES.items()),
            "different registered problems, deadlines or routing controls")
    cells = [tuple(c) for c in proto["cells"]]
    require(proto["repetitions"] == 3 and len(cells) == len(set(cells)) == 60, "different public schedule")
    expected = {(phase, rep, *cell) for phase in PHASES for rep in range(proto["repetitions"]) for cell in cells}
    require(set(pairs) == expected and all(set(p) == {"candidate", "native"} for p in pairs.values()),
            "missing or extra public observation")
    require(all(p["native"]["route"] == "native" for p in pairs.values()), "instrumented native control")

    registered = [c for c in cells if c[3] in ("correct", "wrong")]
    expected_correct = {(key, solver, ms, "correct") for key, (_, limits) in SCOPES.items()
                        for ms in limits for solver in plan["solvers"][key]}
    expected_scopes = {(key, ms) for key, (_, limits) in SCOPES.items() for ms in limits}
    require(len(expected_correct) == 42 and {c for c in registered if c[3] == "correct"} == expected_correct
            and Counter((k, ms) for k, _, ms, mode in registered if mode == "wrong")
            == Counter({scope: 1 for scope in expected_scopes})
            and all(solver in plan["solvers"][k] for k, solver, _, _ in registered),
            "missing correct solver or wrong-output control for a registered case")

    excluded = [c for c in cells if c[3] not in ("correct", "wrong")]
    problems = set(plan["problem_ids"].values())
    switched = [(plan["problem_ids"][k], CONTROL_IDS[mode]) for k, _, _, mode in excluded if mode.startswith("swap-")
                and mode in CONTROL_IDS]
    require(Counter(switched) == Counter((source, dest) for source in problems for dest in problems if source != dest)
            and Counter(plan["problem_ids"][k] for k, _, _, mode in excluded if mode == "unregistered") == Counter(problems)
            and {(k, solver, ms) for k, solver, ms, mode in excluded if mode == "off-limit"}
            == {("2130071", "residue", 13), ("3610093", "residue", 23)}
            and all((k, ms) in expected_scopes for k, _, ms, mode in excluded if mode != "off-limit"),
            "incomplete wrong-ID, unregistered or off-limit panel")

    eligible_pairs = {key: p for key, p in pairs.items() if key[-1] in ("correct", "wrong")}
    result = evaluate(dict(plan, protocol=dict(proto, cells=registered)), eligible_pairs)
    result.pop("swapped_id_failures")  # All excluded controls are evaluated below.
    for case in result["cases"]:
        key, ms = case["input"], case["limit_ms"]
        wrong = [p for (_, _, size, _, limit, mode), p in eligible_pairs.items()
                 if (size, limit, mode) == (key, ms, "wrong")]
        if any(row["verdict"] != WA for p in wrong for row in p.values()):
            case["passes"] = False
            case["failures"].append("wrong expected output did not receive WA on every measured and native trial")
            result["passes"] = False

    routing = []
    for cell in excluded:
        key, solver, ms, mode = cell
        failures = []
        for phase in PHASES:
            for rep in range(proto["repetitions"]):
                for arm, row in pairs[phase, rep, *cell].items():
                    if (row["route"], row["verdict"]) != ("native", AC):
                        failures.append(dict(boot=phase, repetition=rep, arm=arm, route=row["route"], verdict=row["verdict"]))
        routing.append(dict(input=key, solver=solver, limit_ms=ms, mode=mode,
                            problem_id=CONTROL_IDS.get(mode, plan["problem_ids"][key]), failures=failures))
    result["routing_controls"] = dict(cells=routing, passes=all(not r["failures"] for r in routing),
        boots={phase: resource_cost([p for key, p in pairs.items() if key[0] == phase and key[-1] not in ("correct", "wrong")])
               for phase in PHASES})
    result["passes"] = result["passes"] and result["routing_controls"]["passes"]
    result["all_boots"] = {phase: resource_cost([p for key, p in pairs.items() if key[0] == phase]) for phase in PHASES}
    return result
