"""Reconcile corrected graph clock decisions, fallback costs and six-run native variability."""
import argparse
import base64
from collections import Counter, defaultdict
from fractions import Fraction
import json
from pathlib import Path
import tarfile

from margin import HERE, SOURCE, cutoffs, derive, read, require, sha
import verify_cutoffs as historical
import coin_panel
from panel import AC, TLE, route
from receipt_checks import summarize, verified_trials

FREEZE = "5b0b98b8f8684e766dd0be028accbd723260f476"
REG = "50f100c14b0f74204df15164f7db344e1aff0f51939e8bedd12e8885eaa4812d"


def registered(payload):
    plan, parent = derive()
    reg = read(HERE / "registration.json")
    actual = sha((HERE / "plan.json").read_bytes())
    require(sha((HERE / "registration.json").read_bytes()) == REG and read(HERE / "plan.json") == plan and
            reg["payload"] == {**parent["payload"], "plan.json": actual} and
            all(reg[k] == parent[k] for k in ("base_files", "base_archive_sha256")), "different registered study")
    artifacts = {}
    if payload:
        require(sha(payload.read_bytes()) == reg["archive_sha256"], "different registered guest")
        with tarfile.open(payload) as archive:
            members = {m.name: archive.extractfile(m).read() for m in archive}
        require({k: sha(v) for k,v in members.items()} == reg["payload"], "different guest member")
        for solver, digest in plan["binaries"].items():
            blob = members["bin/"+solver]
            require(sha(blob) == digest, "different submitted graph binary")
            artifacts[solver] = dict(name="Main", mode="exec", data_b64=base64.b64encode(blob).decode())
    return plan, reg, artifacts


def mixed_cells(rows, repeats):
    cells = defaultdict(list)
    for row in rows:
        cells[tuple(row["cell"][1:])].append((row["requests"]["native"]["receipt"]["status"], row["route"]))
    mixed = []
    for cell, runs in sorted(cells.items()):
        require(len(runs) == repeats, "missing native replicate")
        outcomes = Counter(status for status, _ in runs)
        if len(outcomes) > 1:
            mixed.append(dict(cell=cell, native=outcomes, routes=Counter(choice for _, choice in runs)))
    return mixed


def report(rows):
    stats = summarize(rows)
    stats.pop("groups")
    direct = len(rows)-stats["routes"]["fallback"]
    incorrect = sum(stats["meter_outcomes"][k] for k in ("false_ac", "false_tle"))
    stats.update(direct_fraction=str(Fraction(direct, len(rows))),
                 direct_precision=str(Fraction(direct-incorrect, direct)) if direct else None,
                 inflight_direct_timeouts=sum(r["route"] == "timed_out" and
                     r["requests"]["clock"]["receipt"]["work_measurement_execution"]["termination_source"] ==
                     "durante_work_clock" for r in rows),
                 fallback_cpu_ns=sum(r["requests"]["fallback"]["receipt"]["cpu_time_ns"] for r in rows
                                     if r["route"] == "fallback"),
                 direct_errors=incorrect,
                 native_mixed=mixed_cells(rows, 3))
    stats["clock_cpu_ns"] = stats["total_hybrid_cpu_ns"]-stats["fallback_cpu_ns"]
    return stats


def replay(payload=None):
    plan, reg, artifacts = registered(payload)
    proto = plan["protocol"]
    historical_result = historical.replay()
    before = historical_result["centers"]
    require(all(r["matching_paired_direct_errors"] == 6 and r["confirmed_on_both_boots"]
                for r in before.values()) and len(before) == 2, "different preselected regressions")
    hosts = read(HERE / "evidence/infrastructure.json")
    past = [h for p in (SOURCE, cutoffs.ORIGINAL) for h in read(p / "evidence/infrastructure.json").values()]
    require(set(hosts) == {"primary","repeat"} and
            all(len({h[k] for h in [*hosts.values(), *past]}) == 6 for k in ("boot_sha256", "instance_id", "boot_disk_id")),
            "expected independent fresh guests")
    phases = {}
    pooled = []
    for phase, host in hosts.items():
        rows, steal = verified_trials(phase, host, plan, reg, artifacts, evidence=HERE / "evidence",
                                     registration_commit=FREEZE, route=route, statuses=(AC,TLE), request_builder=coin_panel.request)
        ample = [r for r in rows if r["cell"][3] == proto["ample_ms"]]
        bounded = [r for r in rows if r["cell"][3] != proto["ample_ms"]]
        pooled.extend(bounded)
        require(len(ample) == 36 and len(bounded) == 192 and all(
            r["route"] == "accepted" and r["requests"]["native"]["receipt"]["status"] == AC for r in ample),
            "lost registered controls")
        new = str(proto["new_graph"][0])
        transfer = report([r for r in bounded if r["cell"][1] == new])
        old_rows = [r for r in bounded if r["cell"][1] != new]
        regressions = report(old_rows)
        old_solvers = {center["solver"] for center in proto["centers"]}
        matched = report([r for r in old_rows if r["cell"][2] in old_solvers])
        preceding = historical_result["phases"][phase]["bounded"]
        require(matched["trials"] == preceding["trials"] == 36, "different historical cutoff grid")
        comparison_fields = ("trials", "routes", "meter_outcomes", "hybrid_outcomes",
                             "total_hybrid_cpu_ns", "total_control_cpu_ns", "total_hybrid_over_native_cpu")
        targeted = {}
        centers_deferred = True
        for center in proto["centers"]:
            ms = center["limit_ms"]
            key = center["size"] + "/" + center["solver"]
            selected = dict(center, hypothesis=before[key]["hypothesis"])
            probes = {str(t): historical.probe(bounded, selected, t) for t in (ms-1, ms, ms+1)}
            targeted[key] = probes
            centers_deferred &= probes[str(ms)]["routes"].get("fallback", 0) == 3
        qualifies = (centers_deferred and (regressions["direct_errors"] + transfer["direct_errors"] == 0) and
                     all(s["cells"]["issued_on_mixed_native"] == 0 for s in (transfer, regressions)) and
                     transfer["routes"]["accepted"] > 0 and transfer["inflight_direct_timeouts"] > 0 and
                     Fraction(transfer["direct_fraction"]) >= Fraction(1,4))
        phases[phase] = dict(new_graph=transfer, prior_graphs=regressions,
                             historical_cutoff_grid={arm:{k:stats[k] for k in comparison_fields} for arm,stats in
                                                     (("earlier",preceding), ("corrected",matched))},
                             targeted=targeted, ample=report(ample),
                             http_requests=sum(len(r["requests"]) for r in rows), steal_ticks=steal, qualifies=qualifies)
    mixed = mixed_cells(pooled, 6)
    qualifies = all(h["qualifies"] for h in phases.values()) and all(set(c["routes"]) == {"fallback"} for c in mixed)
    return dict(prior_centers=before, phases=phases, mixed_native_across_boots=mixed,
                registered_criterion_met=qualifies)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--payload", type=Path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    result = replay(args.payload)
    if args.verify:
        require(json.loads(json.dumps(result)) == read(HERE / "results.json"), "different published results")
        print("Verified calibrated bounds, graph cutoff regressions and prospective controls across 456 real trials.")
    else:
        print(json.dumps(result, indent=2))
