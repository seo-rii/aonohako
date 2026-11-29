"""Replay real AC, WA and TLE judgments and conditional native confirmation."""
import argparse
import base64
from collections import Counter, defaultdict
from fractions import Fraction
import json
from pathlib import Path
import runpy
from statistics import median
import sys
import tarfile

import prepare
from verdict import AC, WA, TLE, route

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(prepare.LIVE))
from receipt_checks import read, require, verified_trials

FREEZE = "43bf3aab82802c77504855f4b3efe985e2a045d3"
REG = "cc045a3df2b807627532c49627b247ff5ac60dd658cd4c88288f4187089d527e"
ROUTES = {"accepted":AC, "wrong_answer":WA, "timed_out":TLE}
NAMES = {AC:"AC", WA:"WA", TLE:"TLE"}


def registered(payload):
    plan, reg = read(HERE/"plan.json"), read(HERE/"registration.json")
    old, base = read(prepare.LIVE/"plan.json"), read(prepare.LIVE/"registration.json")
    sha = prepare.sha
    require(sha((HERE/"registration.json").read_bytes()) == REG and
            sha((prepare.LIVE/"registration.json").read_bytes()) == prepare.LIVE_REG == plan["parent_registration"] and
            sha((prepare.LIVE/"plan.json").read_bytes()) == base["payload"]["plan.json"] and
            sha((HERE/"plan.json").read_bytes()) == reg["payload"]["plan.json"] and
            read(HERE/"protocol.json") == plan["protocol"], "different frozen plan or source registration")
    live_tools = runpy.run_path(str(prepare.LIVE/"prepare.py"))
    require(all(plan[k] == v == old[k] for k,v in live_tools["calibrated"]().items()) and
            all(plan[k] == old[k] for k in ("inputs","controller","runtime","flags")) and
            all(reg[k] == base[k] for k in ("base_archive_sha256","base_files")) and reg["expected_rows"] == {".":96},
            "different historical price, input, limits or runtime")
    for src in ("guest.py","verdict.py"):
        require(sha((HERE/src).read_bytes()) == reg["payload"][src], "different guest source")
    require(sha((prepare.LIVE/"panel.py").read_bytes()) == reg["payload"]["panel.py"] == base["payload"]["panel.py"]
            and sha((HERE/"solvers.cpp").read_bytes()) == plan["source_sha256"], "changed solver or request path")
    binaries = plan["binaries"]
    old_edit = read(prepare.EDIT/"plan.json")
    require(set(binaries) == set(plan["protocol"]["solvers"]) == set(prepare.DEFINES) | {"antidiagonal"} and
            len(set(binaries.values())) == 4 and binaries["antidiagonal"] == old_edit["binaries"]["antidiagonal"] and
            set(binaries[k] for k in prepare.DEFINES).isdisjoint(old_edit["binaries"].values()) and
            all(reg["payload"]["bin/"+k] == v for k,v in binaries.items()), "different solver or missing holdout")
    artifacts = {}
    if payload:
        require(sha(payload.read_bytes()) == reg["archive_sha256"], "different guest overlay")
        with tarfile.open(payload) as t:
            blobs = {member.name:t.extractfile(member).read() for member in t}
        require({k:sha(v) for k,v in blobs.items()} == reg["payload"], "invalid payload manifest")
        for k in binaries:
            artifacts[k] = dict(name="Main",mode="exec",data_b64=base64.b64encode(blobs["bin/"+k]).decode())
    return plan,reg,artifacts


def confusion(actual, control):
    return NAMES[actual]+" / "+NAMES[control]


def summarize(rows):
    decisions, native, meter, hybrid, fallback_from, stops = [Counter() for _ in range(6)]
    cells = defaultdict(list)
    cpu_ratios = []
    cost = control_cost = 0
    for row in rows:
        rep,size,solver,limit = row["cell"]
        calls = row["requests"]
        ordinary, clock = (calls[k]["receipt"] for k in ("native","clock"))
        confirmed = calls.get("fallback")
        final = confirmed["receipt"] if confirmed else clock
        native[ordinary["status"]] += 1
        decision = row["route"]
        decisions[decision] += 1
        execution = clock["work_measurement_execution"]
        stops[execution["termination_source"]] += 1
        if confirmed:
            fallback_from[confusion(clock["status"],final["status"])] += 1
        else:
            require(ROUTES[decision] == clock["status"], "issued route contradicts clock verdict")
            meter[confusion(clock["status"],ordinary["status"])] += 1
        hybrid[confusion(final["status"],ordinary["status"])] += 1
        used = clock["cpu_time_ns"]+(final["cpu_time_ns"] if confirmed else 0)
        cost += used
        control_cost += ordinary["cpu_time_ns"]
        cpu_ratios.append(Fraction(used,ordinary["cpu_time_ns"]))
        cells[size,solver,limit].append((rep,decision,ordinary["status"],final["status"]))
    counts, details = Counter(), []
    for (size,solver,limit), group in cells.items():
        require(sorted(row[0] for row in group) == [0,1,2], "incomplete cell triplicate")
        stable = len({v[2] for v in group}) == 1
        choices = {v[1] for v in group}
        if not stable:
            counts["mixed_native"] += 1
            counts["issued_on_mixed_native"] += choices != {"fallback"}
        if len(choices) != 1:
            counts["mixed_route"] += 1
        elif choices == {"fallback"}:
            counts["fallback"] += 1
        elif stable:
            issued = ROUTES[next(iter(choices))]
            counts[("correct_" if issued == group[0][2] else "wrong_")+NAMES[issued]] += 1
        details.append(dict(size=size, solver=solver, limit_ms=limit, observations=sorted(group)))
    wrong = sum(v for key,v in meter.items() if len(set(key.split(" / ")))!=1)
    qualifies = not wrong and not counts["issued_on_mixed_native"] and all(counts["correct_"+k]>0 for k in ("AC","WA","TLE"))
    return dict(trials=len(rows),http_requests=2*len(rows)+decisions["fallback"],routes=decisions,native=native,
                meter_vs_native=meter,hybrid_vs_native=hybrid,clock_vs_native_fallback=fallback_from,
                clock_terminations=stops,cells=counts,meter_criterion=qualifies,median_hybrid_over_native_cpu=str(median(cpu_ratios)),
                total_hybrid_over_native_cpu=str(Fraction(cost,control_cost)),hybrid_cpu_ns=cost,native_cpu_ns=control_cost,
                details=details)


def replay(payload=None):
    plan, reg, artifacts = registered(payload)
    hosts = read(HERE/"evidence/infrastructure.json")
    original = read(prepare.LIVE/"evidence/infrastructure.json")
    require(set(hosts) == {"primary","repeat"} and all(len({h[k] for h in [*hosts.values(), *original.values()]}) == 4
            for k in ("boot_sha256","instance_id","boot_disk_id")), "duplicate/missing guest")
    boots = {}
    for phase, host in hosts.items():
        rows,steal = verified_trials(phase,host,plan,reg,artifacts,evidence=HERE/"evidence",
                                     registration_commit=FREEZE,route=route,statuses=(AC,WA,TLE))
        groups = defaultdict(list)
        for row in rows:
            _,size,solver,_ = row["cell"]
            truth = int(plan["inputs"][size]["expected_stdout"])
            output = -1 if solver == "immediate-wrong" else truth+1 if solver == "computed-wrong" else truth
            for sample in row["requests"].values():
                if sample["receipt"]["status"] in (AC, WA):
                    require(sample["stdout"] == f"{output}\n", "natural exit differs from registered implementation")
            groups[solver].append(row)
        solvers = {}
        for solver, samples in groups.items():
            result = summarize(samples)
            result.pop("details")
            solvers[solver] = result
        boots[phase] = dict(**summarize(rows), solvers=solvers, steal_ticks=steal)
    return boots


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--verify",action="store_true")
    p.add_argument("--payload",type=Path)
    args=p.parse_args(); result=replay(args.payload)
    if args.verify:
        require(json.loads(json.dumps(result)) == read(HERE/"results.json"), "different published verdicts or costs")
        print("Verified 192 actual live-clock decisions, independent native controls and every conditional fallback.")
    else:
        print(json.dumps(result,indent=2))
