"""Reconstruct the registered shortest-paths trials, routing decisions, costs and controls."""
import argparse
import base64
from collections import defaultdict
from fractions import Fraction
import gzip
import json
from pathlib import Path
import sys
import tarfile

import prepare

sys.path.append(str(prepare.COIN))
import coin_panel
from panel import AC, TLE, route, sha
from receipt_checks import require, summarize, verified_trials

HERE = prepare.HERE
FREEZE = "d446d7de1dcedf47c1ee644a7dee5db404320b4e"
REG = "75d60c1de01fa9b383b77261f7f37a5d815de080de7a34af90ef3bd4cdc79bee"


def registered(payload=None):
    plan, reg = prepare.read(HERE/"plan.json"), prepare.read(HERE/"registration.json")
    proto = prepare.read(HERE/"protocol.json")
    require(sha((HERE/"registration.json").read_bytes()) == REG and
            sha((HERE/"plan.json").read_bytes()) == reg["payload"]["plan.json"] and proto == plan["protocol"],
            "different registration")
    base, base_plan = prepare.read(prepare.COIN/"registration.json"), prepare.read(prepare.COIN/"plan.json")
    history = prepare.read(prepare.TRAIN/"registration.json")["plans"]["v13"]["cases"]
    old_host = prepare.read(prepare.TRAIN/"evidence/infrastructure.json")["primary"]
    journal = prepare.TRAIN/"evidence/v13/primary/trials.jsonl.gz"
    require(sha(gzip.decompress(journal.read_bytes())) == old_host["files"]["v13/trials.jsonl"] and
            all(plan[k] == v for k,v in prepare.calibration().items()) and
            all(plan[k] == base_plan[k] for k in ("runtime","controller")) and
            all(reg[k] == base[k] for k in ("base_files","base_archive_sha256")), "different historical data")
    expected = prepare.inputs(proto,Fraction(plan["reference_ns_per_vertex"]))
    require(plan["inputs"] == expected and all(d["stdin"] != history["block8"]["stdin"] for d in expected.values()),
            "different held-out input or oracle")
    files = prepare.guest_files()
    require(set(plan["binaries"]) == set(proto["solvers"]) and
            all(h == history[s]["binary_sha256"] for s,h in plan["binaries"].items() if s != "radix") and
            plan["binaries"]["radix"] not in {c["binary_sha256"] for c in history.values()} and
            sha((HERE/"radix.cpp").read_bytes()) == plan["radix_source_sha256"] and
            all(sha(blob) == reg["payload"][k] for k,blob in files.items()), "different solvers or guest code")
    artifacts = {}
    if payload:
        require(sha(payload.read_bytes()) == reg["archive_sha256"], "different payload")
        with tarfile.open(payload) as src:
            blobs = {m.name:src.extractfile(m).read() for m in src}
        require({k:sha(v) for k,v in blobs.items()} == reg["payload"], "different payload manifest")
        for solver,digest in plan["binaries"].items():
            data = blobs["bin/"+solver]
            require(sha(data) == digest, "different registered ELF")
            artifacts[solver] = dict(name="Main",mode="exec",data_b64=base64.b64encode(data).decode())
    return plan,reg,artifacts


def ample_intervals(pairs, lower, upper):
    # Every native completion and every independent work count must support the claimed interval.
    native = [Fraction(t,1_000_000) for t,_ in pairs]
    low = [lower*w/1_000_000 for _,w in pairs]
    high = [upper*w/1_000_000 for _,w in pairs]
    result = {}
    for start,stop,name in ((max(native),min(low),"false_tle"),(max(high),min(native),"false_ac")):
        first, last = max(1,-(-start//1)), -(-stop//1)-1
        if first <= last:
            result[name] = [first,last]
    return result


def replay(payload=None):
    plan,reg,artifacts = registered(payload)
    hosts = prepare.read(HERE/"evidence/infrastructure.json")
    history = prepare.read(prepare.TRAIN/"evidence/infrastructure.json")
    require(set(hosts) == {"primary","repeat"}, "missing guest")
    for field, old_field in (("instance_id","instance_id_sha256"),("boot_disk_id","disk_id_sha256"),("boot_sha256","boot_sha256")):
        current = [v[field] if field == "boot_sha256" else sha(str(v[field]).encode()) for v in hosts.values()]
        require(len(set(current + [h[old_field] for h in history.values()])) == 4, "guest reused")
    result = {}
    for phase,host in hosts.items():
        rows,steal = verified_trials(phase,host,plan,reg,artifacts,evidence=HERE/"evidence",registration_commit=FREEZE,
                                     route=route,statuses=(AC,TLE),request_builder=coin_panel.request)
        bounded = [r for r in rows if r["cell"][-1] != plan["protocol"]["ample_ms"]]
        ample = [r for r in rows if r["cell"][-1] == plan["protocol"]["ample_ms"]]
        require(len(bounded) == 96 and len(ample) == 24, "different registered schedule")
        stats = summarize(bounded)
        # The registered gate specifically requires at least one in-flight work stop.
        qualifies = stats["meter_criterion"] and stats["clock_terminations"]["durante_work_clock"] > 0
        pairs = defaultdict(list)
        for row in ample:
            _,size,solver,_ = row["cell"]
            require(row["route"] == "accepted" and row["requests"]["native"]["receipt"]["status"] == AC, "bad ample control")
            work = row["requests"]["clock"]["receipt"]["work_measurement"]
            pairs[size,solver].append((row["requests"]["native"]["receipt"]["cpu_time_ns"],work["instructions"]+work["rep_bytes"]))
        intervals = []
        for (size,solver),samples in sorted(pairs.items()):
            require(len(samples) == 3, "incomplete ample triplicate")
            counterexamples = ample_intervals(samples,Fraction(plan["lower"]),Fraction(plan["upper"]))
            intervals.append(dict(size=size,solver=solver,native_ns=[t for t,_ in samples],work=[w for _,w in samples],
                                  hypothetical_false_direct_ms=counterexamples))
        solvers = {}
        for solver in plan["protocol"]["solvers"]:
            subset = summarize([r for r in bounded if r["cell"][2] == solver])
            solvers[solver] = {k:subset[k] for k in ("routes","meter_outcomes","hybrid_outcomes","cells","clock_terminations")}
        anchor = summarize(ample)
        result[phase] = dict(bounded=stats,ample=anchor,by_solver=solvers,ample_intervals=intervals,steal_ticks=steal,
                             qualifies_registered_grid=qualifies,total_http=stats["http_requests"]+anchor["http_requests"])
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--payload",type=Path)
    parser.add_argument("--verify",action="store_true")
    args = parser.parse_args()
    result = replay(args.payload)
    if args.verify:
        require(json.loads(json.dumps(result)) == prepare.read(HERE/"results.json"),"different published results")
        print("Verified 240 shortest-paths trials and every underlying HTTP receipt.")
    else:
        print(json.dumps(result,indent=2))
