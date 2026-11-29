"""Verify the preregistered graph solver trials, independent controls and charged target CPU."""
import argparse
import base64
from collections import Counter, defaultdict
from fractions import Fraction
import json
from pathlib import Path
import tarfile

from holdouts import HERE, SOURCE, cutoffs, derive, read, require, sha
from verify_margin import AC, TLE, coin_panel, mixed_cells, report, route, verified_trials

FREEZE = "86287ff27d63253cdf60da27a148673bc68da4ae"
REG = "4c0e6af7b679e7bd0899be7f7d154111c7734493e2043bead93a3613ae7c07e6"


def registered(payload):
    expected, parent = derive()
    plan = read(HERE / "plan.json")
    reg = read(HERE / "registration.json")
    require(sha((HERE / "registration.json").read_bytes()) == REG and
            all(plan[key] == value for key, value in expected.items()) and
            set(plan) == set(expected) | {"binaries", "compiler"}, "different frozen plan")
    solvers = plan["protocol"]["solvers"]
    history = read(cutoffs.prepare.TRAIN / "registration.json")["plans"]["v13"]["cases"]
    seen = {r["binary_sha256"] for r in history.values()} | set(read(SOURCE / "plan.json")["binaries"].values())
    hashes = set(plan["binaries"].values())
    require(set(solvers) == set(plan["binaries"]) and len(solvers) == len(hashes) and
            hashes.isdisjoint(seen), "expected distinct held-out solvers")
    harness = {k: sha(v) for k, v in cutoffs.prepare.guest_files().items()}
    manifest = {**harness, "plan.json": sha((HERE / "plan.json").read_bytes()),
                **{"bin/" + key: digest for key, digest in plan["binaries"].items()}}
    require(manifest == reg["payload"] and all(h == parent["payload"][k] for k, h in harness.items()) and
            all(reg[k] == parent[k] for k in ("base_files", "base_archive_sha256")), "guest manifest or base")
    artifacts = {}
    if payload:
        require(sha(payload.read_bytes()) == reg["archive_sha256"], "different overlay")
        with tarfile.open(payload) as archive:
            members = archive.getmembers()
            require([m.name for m in members] == sorted(manifest), "missing, duplicate or extra files")
            for member in members:
                executable = member.name.startswith("bin/")
                require(member.isfile() and member.mode == (0o755 if executable else 0o644), "guest member mode")
                data = archive.extractfile(member).read()
                require(sha(data) == manifest[member.name], "different guest member")
                if executable:
                    artifacts[member.name[4:]] = dict(name="Main", mode="exec", data_b64=base64.b64encode(data).decode())
    return plan, reg, artifacts


def solver_passes(stats):
    return (Fraction(stats["direct_fraction"]) >= Fraction(1, 4) and stats["direct_errors"] == 0 and
            stats["meter_outcomes"]["correct_ac"] > 0 and stats["inflight_direct_timeouts"] > 0 and
            stats["cells"]["mixed_route"] == 0)


def summarize_ample(rows, plan):
    samples = defaultdict(list)
    for row in rows:
        _, size, solver, _ = row["cell"]
        native = row["requests"]["native"]["receipt"]
        clock = row["requests"]["clock"]["receipt"]
        work = clock["work_measurement"]
        require(row["route"] == "accepted" and native["status"] == AC and
                work["complete"] and work["quality"] == "uninterrupted", "incomplete ample controls")
        samples[size, solver].append((native["cpu_time_ns"], work["instructions"] + work["rep_bytes"]))
    lower, upper = Fraction(plan["lower"]), Fraction(plan["upper"])
    result = []
    for size in plan["inputs"]:
        for solver in plan["protocol"]["solvers"]:
            pairs = samples[size, solver]
            require(len(pairs) == 2 * plan["protocol"]["repetitions"], "missing ample repeat")
            result.append(dict(size=size, solver=solver, native_ns=[t for t, _ in pairs], work=[w for _, w in pairs],
                               hypothetical_false_direct_ms=cutoffs.original["ample_intervals"](pairs, lower, upper)))
    return result


def replay(payload=None):
    plan, reg, artifacts = registered(payload)
    evidence = HERE / "evidence"
    hosts = read(evidence / "infrastructure.json")
    past = [host for directory in (SOURCE, HERE.parent / "gce-v13-paths-confirm")
            for host in read(directory / "evidence/infrastructure.json").values()]
    require(set(hosts) == {"primary", "repeat"} and
            all(len({h[k] for h in [*hosts.values(), *past]}) == 6 for k in ("boot_sha256", "instance_id", "boot_disk_id")),
            "expected independent guests")
    phases = {}
    all_bounded = []
    all_ample = []
    for phase, host in hosts.items():
        rows, steal = verified_trials(phase, host, plan, reg, artifacts, evidence=evidence,
                                      registration_commit=FREEZE, route=route, statuses=(AC,TLE),
                                      request_builder=coin_panel.request)
        ample = [r for r in rows if r["cell"][-1] == plan["protocol"]["ample_ms"]]
        bounded = [r for r in rows if r["cell"][-1] != plan["protocol"]["ample_ms"]]
        all_ample.extend(ample)
        all_bounded.extend(bounded)
        by_solver = {}
        disagreements = []
        for solver in plan["protocol"]["solvers"]:
            group = [r for r in bounded if r["cell"][2] == solver]
            stats = report(group)
            native_pairs = Counter()
            for row in group:
                control = row["requests"]["native"]["receipt"]["status"]
                fallback = row["requests"].get("fallback")
                actual = (fallback or row["requests"]["clock"])["receipt"]["status"]
                if fallback:
                    prefix = "both_" if control == actual else "fallback_"
                    native_pairs[prefix + ("ac" if actual == AC else "tle")] += 1
                if actual != control:
                    disagreements.append(dict(cell=row["cell"], route=row["route"], control=control, issued=actual))
            graph_totals = {}
            for size in plan["inputs"]:
                subset = report([r for r in group if r["cell"][1] == size])
                graph_totals[size] = {k: subset[k] for k in ("trials", "routes", "direct_errors",
                    "meter_outcomes", "hybrid_outcomes", "total_control_cpu_ns", "total_hybrid_cpu_ns")}
            stats["by_graph"] = graph_totals
            stats["native_pairs"] = native_pairs
            stats["qualifies"] = solver_passes(stats)
            by_solver[solver] = stats
        phases[phase] = dict(by_solver=by_solver, bounded=report(bounded), ample=report(ample),
                             disagreements=disagreements, steal_ticks=steal,
                             http_requests=sum(len(r["requests"]) for r in rows))
    mixed = mixed_cells(all_bounded, 2 * plan["protocol"]["repetitions"])
    intervals = summarize_ample(all_ample, plan)
    return dict(phases=phases, mixed_native_across_boots=mixed, ample_intervals=intervals,
                live_criterion_met=all(s["qualifies"] for p in phases.values() for s in p["by_solver"].values())
                and all(set(r["routes"]) == {"fallback"} for r in mixed))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--payload", type=Path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    result = replay(args.payload)
    if args.verify:
        require(json.loads(json.dumps(result)) == read(HERE / "results.json"), "different published results")
        print("Verified both guests' independent controls, clock routing and conditional execution costs.")
    else:
        print(json.dumps(result, indent=2))
