"""Verify the public calls and export the exact shared model and registry used on both guests."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

from prepare_shared import GRAPH, HERE, REGISTRY, derive, exported, load, sha
from replay_pilot import AC, PHASES, TLE, WA, check_registration, collect, require
from shared_panel import ordinary

FREEZE = "8118cf7c356311af30da341587615694735e0c0a"
REGISTRATION = "7c305755699b7ec1d245b0c056e66c3482d3a2da688f8203bd93bd2c08a49b7d"


def verify_scope(plan, env, public):
    registry = json.loads(env[REGISTRY])
    require(registry["schema"] == (2 if public else 1), "wrong registry version")
    expected = []
    for key, data in plan["inputs"].items():
        for limit in data["limits_ms"]:
            item = dict(problem_id=plan["problem_ids"][key], source_language="CPP20",
                        stdin_sha256=sha(data["stdin"].encode()), time_ms=limit,
                        model_binding=plan["models"]["candidate"]["binding"])
            if public:
                item.update(wall_time_ms=plan["protocol"]["nominal_wall_ms"], memory_mb=plan["protocol"]["nominal_memory_mb"])
            expected.append(item)
    def ordered(cases):
        return sorted(json.dumps(item, sort_keys=True) for item in cases)

    require(ordered(registry["cases"]) == ordered(expected), "unexpected problem, input, limits or model")
    for flag in ("AONOHAKO_DURANTE_JUDGE_AUTO", "AONOHAKO_DURANTE_JUDGE_AUTO_CONFIRM_TIMEOUT"):
        require(env[flag] == ("on" if public else "off"), "unexpected ordinary judging policy")


def resource_cost(pairs):
    candidate = [p["candidate"] for p in pairs]
    native = [p["native"] for p in pairs]
    return dict(trials=len(pairs), routes=dict(Counter(r["route"] for r in candidate)),
                direct_ac=sum(r["route"] == "direct" and r["verdict"] == AC for r in candidate),
                direct_wa=sum(r["route"] == "direct" and r["verdict"] == WA for r in candidate),
                confirmed_outcomes=dict(Counter(r["verdict"] for r in candidate if r["route"] == "confirmed")),
                agreements=sum(a["verdict"] == b["verdict"] for a, b in zip(candidate, native, strict=True)),
                first_cpu_ns=sum(r["first_cpu_ns"] or 0 for r in candidate),
                candidate_final_cpu_ns=sum(r["final_cpu_ns"] for r in candidate),
                native_cpu_ns=sum(r["final_cpu_ns"] for r in native),
                candidate_elapsed_ns=sum(r["elapsed_ns"] for r in candidate),
                native_elapsed_ns=sum(r["elapsed_ns"] for r in native))


def evaluate(plan, pairs):
    repetitions = plan["protocol"]["repetitions"]
    cells = plan["protocol"]["cells"]
    expected = {(p, r, *c) for p in PHASES for r in range(repetitions) for c in cells}
    require(set(pairs) == expected and all(set(v) == {"native", "candidate"} for v in pairs.values()),
            "missing or extra scheduled public pair")
    groups = {(k, ms): dict(problem_id=plan["problem_ids"][k], input=k, limit_ms=ms,
                             failures=[], mixed_native=[], disagreements=[], solvers={}, boots={})
              for k, data in plan["inputs"].items() for ms in data["limits_ms"]}
    control_failures = []
    for key, solver, limit, mode in cells:
        samples = [(phase, rep, pairs[phase, rep, key, solver, limit, mode])
                   for phase in PHASES for rep in range(repetitions)]
        if mode == "swapped-id":
            if not all(r["verdict"] == AC and r["route"] == "native" for _, _, p in samples for r in p.values()):
                control_failures.append([key, solver, limit])
            continue
        group = groups[key, limit]
        native = Counter(p["native"]["verdict"] for _, _, p in samples)
        if mode == "correct":
            outcomes = Counter((p["candidate"]["route"], p["candidate"]["verdict"]) for _, _, p in samples)
            group["solvers"][solver] = dict(native=dict(native),
                                             candidate=[dict(route=route, verdict=verdict, trials=count)
                                                        for (route, verdict), count in sorted(outcomes.items())])
        mixed = len(native) > 1
        if mixed:
            group["mixed_native"].append(dict(solver=solver, mode=mode, outcomes=dict(native)))
        invalid = set()
        for phase, rep, pair in samples:
            clock = pair["candidate"]
            n, c, route = pair["native"]["verdict"], clock["verdict"], clock["route"]
            if n != c:
                group["disagreements"].append(dict(solver=solver, mode=mode, phase=phase, repetition=rep,
                                                   native=n, candidate=c, route=route))
            desired = WA if mode == "wrong" else AC
            if route not in ("direct", "confirmed") or n not in (desired, TLE) or c not in (desired, TLE):
                invalid.add("unexpected route or verdict")
            if route == "direct" and (mixed or c != desired or n != c):
                invalid.add("direct decision on a mixed or mismatched native control")
            if not mixed and c != n:
                invalid.add("disagrees with unanimous native controls")
        group["failures"].extend(f"{solver}/{mode}: {issue}" for issue in sorted(invalid))
    for (key, limit), group in groups.items():
        for phase in PHASES:
            tested = [p for (boot, _, size, _, ms, mode), p in pairs.items()
                      if boot == phase and size == key and ms == limit and mode != "swapped-id"]
            stats = resource_cost(tested)
            group["boots"][phase] = stats
            if not stats["direct_ac"] or not stats["direct_wa"]:
                group["failures"].append(f"{phase}: missing required direct correct or wrong answer")
        group["passes"] = not group["failures"]
    boots = {phase: resource_cost([p for k, p in pairs.items() if k[0] == phase]) for phase in PHASES}
    families = {problem: {phase: resource_cost([p for (boot, _, key, _, _, mode), p in pairs.items()
                                                 if boot == phase and mode != "swapped-id" and plan["problem_ids"][key] == problem])
                          for phase in PHASES} for problem in sorted(set(plan["problem_ids"].values()))}
    return dict(passes=not control_failures and all(g["passes"] for g in groups.values()), families=families,
                swapped_id_failures=control_failures, boots=boots, cases=list(groups.values()))


def replay(payload=None):
    plan, parent, graph = derive()
    frozen = load(HERE / "registration.json")
    plan["binaries"] = {name[4:]: digest for name, digest in frozen["payload"].items() if name.startswith("bin/")}
    require(set(plan["binaries"]) == {solver for group in plan["solvers"].values() for solver in group}
            and all(plan["binaries"][k] == v for k, v in graph["binaries"].items()), "different submissions")
    _, reg = check_registration(HERE, REGISTRATION, payload, plan, parent, request_builder=ordinary)
    require(sha((HERE / "shared_panel.py").read_bytes()) == reg["payload"]["shared_panel.py"], "different public harness")
    environments = {}
    for role in ("controller", "worker"):
        data = exported(plan, role == "controller")
        require(sha(data) == reg["payload"][role + "-env.json"], "different installed configuration")
        verify_scope(plan, json.loads(data), role == "controller")
        environments[role] = data
    result = evaluate(plan, collect(plan, reg, folder=HERE, previous=GRAPH, freeze=FREEZE))
    return result, environments


def main(folder=HERE, study_replay=replay):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--payload", type=Path)
    flags = cli.add_mutually_exclusive_group()
    flags.add_argument("--verify", action="store_true")
    flags.add_argument("--controller-env", action="store_true")
    flags.add_argument("--worker-env", action="store_true")
    args = cli.parse_args()
    result, env = study_replay(args.payload)
    if args.verify or args.controller_env or args.worker_env:
        require(result == load(folder / "results.json"), "published joint result differs from verified calls")
    if args.controller_env or args.worker_env:
        require(result["passes"], "shared clock did not meet the preregistered gate")
        sys.stdout.buffer.write(env["controller" if args.controller_env else "worker"])
    elif args.verify:
        boots = result.get("all_boots", result["boots"])
        print(f"Verified {2 * sum(x['trials'] for x in boots.values())} public requests; shared configuration passed: {result['passes']}.")
    else:
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
