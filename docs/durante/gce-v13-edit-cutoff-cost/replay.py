"""Reconcile each time-limit decision, native confirmation and paired CPU cost."""
import argparse
import base64
from collections import Counter, defaultdict
from fractions import Fraction
import json
import sys
import tarfile
from pathlib import Path

import prepare
from panel import request, sha
sys.path.insert(0, str(prepare.WRONG))
import cutoff
from cutoff import decision, price_for
from verdict import AC, TLE, WA
from receipt_checks import require
from paired_receipts import ARMS, checked_rows

HERE = Path(__file__).resolve().parent
FREEZE = "40211d8b98d593944226d6e8c4928b09faf16506"
PAYLOAD_SHA = "e8ea7fa2b1f20c4848de255422756256a2a75f9f5fcd7e609d3e0593a69ca7f2"
read = prepare.read


def verify_package(path):
    require(sha((HERE/"registration.json").read_bytes()) == "7e17c23e6b9c9af794a7d18cc69be48b8279dbee430d83dbf7a2ee039e346bd6", "changed registration")
    reg = read(HERE / "registration.json")
    plan = prepare.plan()
    require(reg["archive_sha256"] == PAYLOAD_SHA and read(HERE/"plan.json") == plan and
            sha((HERE/"plan.json").read_bytes()) == reg["payload"]["plan.json"], "changed frozen plan")
    for file, directory in (("guest.py", HERE), ("cutoff.py", HERE), ("panel.py", prepare.LIVE), ("verdict.py", prepare.WRONG)):
        require(sha((directory/file).read_bytes()) == reg["payload"][file], "changed registered source")
    arts = {}
    if path:
        require(sha(path.read_bytes()) == PAYLOAD_SHA, "changed overlay")
        with tarfile.open(path) as tar:
            blobs = {m.name:tar.extractfile(m).read() for m in tar}
        require({k:sha(v) for k,v in blobs.items()} == reg["payload"], "changed package member")
        for name, digest in plan["binaries"].items():
            blob = blobs["bin/"+name]
            require(sha(blob) == digest, "changed executable")
            arts[name] = dict(name="Main", mode="exec", data_b64=base64.b64encode(blob).decode())
    return plan, reg, arts


def summarize(rows, plan):
    stats = {}
    native_cpu = sum(r["requests"]["native"]["receipt"]["cpu_time_ns"] for r in rows)
    for arm in ARMS:
        direct = Counter()
        stops = Counter()
        mismatches = []
        limits = defaultdict(Counter)
        cells = defaultdict(list)
        cost = fallbacks = wrong_direct = 0
        for row in rows:
            rep, size, solver, limit = row["cell"]
            index = plan["inputs"][size]["limits_ms"].index(limit)
            counts = limits[plan["protocol"]["factors"][index]]
            control = row["requests"]["native"]["receipt"]
            meter = row["requests"][arm]["receipt"]
            source = meter["work_measurement_execution"]["termination_source"]
            stops[source] += 1
            route = row["routes"][arm]
            spent = meter["cpu_time_ns"]
            if route == "fallback":
                final = row["requests"][arm+"_fallback"]["receipt"]
                spent += final["cpu_time_ns"]
                counts["fallbacks"] += 1
                fallbacks += 1
            else:
                final = meter
                direct[route] += 1
                counts["direct"] += 1
                if route == "timed_out" and source == "durante_work_clock":
                    counts["in_flight_tle"] += 1
                wrong_direct += final["status"] != control["status"]
            if final["status"] != control["status"]:
                mismatches.append(dict(cell=row["cell"], route=route, native=control["status"], native_ns=control["cpu_time_ns"],
                                       final=final["status"], final_ns=final["cpu_time_ns"]))
            cells[size, solver, limit].append((control["status"], route))
            cost += spent
            counts["cpu_ns"] += spent
            counts["native_cpu_ns"] += control["cpu_time_ns"]
        mixed_direct = sum(len({c for c, _ in samples}) > 1 and any(route != "fallback" for _,route in samples) for samples in cells.values())
        stats[arm] = dict(direct=direct, fallbacks=fallbacks, total_cpu_ns=cost, over_native=str(Fraction(cost, native_cpu)),
                          in_flight_tle=sum(c["in_flight_tle"] for c in limits.values()), terminations=stops,
                          wrong_direct=wrong_direct, mixed_native_with_direct=mixed_direct, by_factor=limits, disagreements=mismatches)
    base, adapt = (stats[a] for a in ARMS)
    cost = Fraction(adapt["total_cpu_ns"], base["total_cpu_ns"])
    coverage = Fraction(sum(adapt["direct"].values()), sum(base["direct"].values()))
    qualifies = (cost <= Fraction(9,10) and coverage >= Fraction(9,10) and not adapt["wrong_direct"] and
                 not adapt["mixed_native_with_direct"] and all(adapt["direct"][k] for k in ("accepted", "wrong_answer")) and
                 adapt["in_flight_tle"] > 0)
    return dict(trials=len(rows), requests=sum(len(row["requests"]) for row in rows), native_cpu_ns=native_cpu,
                adaptive_over_baseline_cpu=str(cost), direct_retained=str(coverage), qualifies=qualifies, **stats)


def replay(payload=None):
    plan, reg, artifacts = verify_package(payload)
    info = read(HERE/"evidence/infrastructure.json")
    require(set(info) == {"primary","repeat"} and all(len({h[k] for h in info.values()}) == 2
            for k in ("boot_sha256","instance_id","boot_disk_id")), "missing independent boot")
    def fixture_stdout(solver, oracle):
        return "-1\n" if solver == "immediate-wrong" else f"{int(oracle)+1}\n" if solver == "computed-wrong" else oracle

    return {p:summarize(checked_rows(p,h,plan,reg,artifacts, evidence=HERE/"evidence", freeze=FREEZE,
                                    routing=cutoff, request=request, fixture_stdout=fixture_stdout),plan)
            for p,h in info.items()}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--payload", type=Path)
    cli.add_argument("--verify", action="store_true")
    args = cli.parse_args()
    result = replay(args.payload)
    if args.verify:
        require(json.loads(json.dumps(result)) == read(HERE/"results.json"), "published results changed")
        print("Verified both clocks, independent native controls, actual fallbacks and paired CPU cost on both guests.")
    else:
        print(json.dumps(result, indent=2))
