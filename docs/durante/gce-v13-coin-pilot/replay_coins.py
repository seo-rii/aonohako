"""Replay both ordinary coin panels before admitting each exact target and deadline."""
from collections import Counter

from prepare_coins import EARLY, HERE, derive
from replay_pilot import AC, PHASES, WA, check_registration, collect, main, qualify, require

FREEZE = "87f7814129e02b24284499c97a7d3ae244d6ca48"
REGISTRATION_SHA256 = "e857e8a62c8b4bc21a2328c90053e9d8dd2a4447abb7146593e7611e5eead916"


def cost(samples):
    return dict(native_control_cpu_ns=sum(v["native"]["final_cpu_ns"] for v in samples),
                candidate_cpu_ns=sum(v["candidate"]["final_cpu_ns"] + (v["candidate"]["first_cpu_ns"] or 0)
                                     for v in samples),
                native_control_elapsed_ns=sum(v["native"]["elapsed_ns"] for v in samples),
                candidate_elapsed_ns=sum(v["candidate"]["elapsed_ns"] for v in samples))


def qualify_coins(plan, pairs):
    proto = plan["protocol"]
    nominees = proto["nominees"]
    probes = [tuple(cell) for cell in proto["cells"] if cell[3] == "correct" and cell[2] != nominees[cell[0]]]
    for cell in probes:
        require(cell[1] == "accumulator", "unexpected solver in boundary probes")
    core = [cell for cell in proto["cells"] if tuple(cell) not in probes]
    core_pairs = {key: value for key, value in pairs.items() if key[2:] not in probes}
    result = qualify(dict(plan, protocol=dict(proto, cells=core)), core_pairs)
    require(set(pairs) == {(boot, rep, *c) for c in proto["cells"] for boot in PHASES
                           for rep in range(proto["repetitions"])}, "incomplete boundary probe pairs")
    results = []
    for cell in probes:
        observed = [pairs[phase, i, *cell] for phase in PHASES for i in range(proto["repetitions"])]
        native = [arms["native"]["verdict"] for arms in observed]
        candidate = [arms["candidate"] for arms in observed]
        mixed = len(set(native)) > 1
        reasons = set()
        for control, run in zip(native, candidate, strict=True):
            if run["route"] not in ("confirmed", "direct"):
                reasons.add("registered boundary probe bypassed the clock")
            if run["route"] == "direct" and (mixed or run["verdict"] != AC or control != run["verdict"]):
                reasons.add("direct boundary verdict on mixed controls or incorrect direct verdict")
            if not mixed and run["verdict"] != control:
                reasons.add("boundary disagreement on unanimous native controls")
        entry = result["nominees"][cell[0]]
        if reasons:
            entry["qualified"] = False
            entry["failures"].extend(f"{cell[1]} at {cell[2]} ms: {reason}" for reason in sorted(reasons))
        results.append(dict(cell=list(cell), native_controls=dict(Counter(native)), mixed=mixed,
                            routes=dict(Counter(run["route"] for run in candidate)),
                            direct_disagreements=sum(run["route"] == "direct" and run["verdict"] != n
                                                     for run, n in zip(candidate, native)),
                            native_confirmation_disagreements=sum(run["route"] == "confirmed" and run["verdict"] != n
                                                                  for run, n in zip(candidate, native))))
    for size, limit in nominees.items():
        for phase in PHASES:
            covered = any(run["candidate"]["route"] == "direct" and run["candidate"]["verdict"] == WA
                          for (boot, _, target, _, ms, mode), run in core_pairs.items()
                          if boot == phase and target == size and ms == limit and mode == "wrong")
            if not covered:
                result["nominees"][size]["qualified"] = False
                result["nominees"][size]["failures"].append(f"{phase}: no direct wrong answer for this nominee")
        result["nominees"][size]["cost"] = cost([arms for (_, _, target, _, ms, mode), arms in pairs.items()
                                                  if target == size and ms == limit and mode == "correct"])
    result["boundary_probes"] = results
    totals = {}
    for phase in PHASES:
        samples = [v for k, v in pairs.items() if k[0] == phase]
        direct = sum(row["candidate"]["route"] == "direct" for row in samples)
        confirmed = sum(row["candidate"]["route"] == "confirmed" for row in samples)
        totals[phase] = dict(pairs=len(samples), public_requests=2 * len(samples), confirmed=confirmed,
                             direct=direct, native_only=len(samples) - direct - confirmed,
                             target_executions=2 * len(samples) + confirmed,
                             **cost(samples))
    result["whole_panel"] = totals
    return result


def replay(payload=None):
    plan, reg = check_registration(HERE, REGISTRATION_SHA256, payload, *derive())
    return plan, qualify_coins(plan, collect(plan, reg, folder=HERE, previous=EARLY, freeze=FREEZE))


if __name__ == "__main__":
    main(HERE, replay)
