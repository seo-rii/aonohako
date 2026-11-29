"""Reconstruct real minimum-coins work stops, fresh native fallback and the paired price comparison."""
import argparse
import base64
from collections import Counter, defaultdict
from fractions import Fraction
import json
from pathlib import Path
import tarfile

import prepare
import coin_panel
from panel import AC, TLE, route, sha
from receipt_checks import require, summarize, verified_trials

HERE = Path(__file__).resolve().parent
FREEZE = "1f2a6b9bc5869f071f38532323ea28f357eebb11"
REG = "796a4b2e0b035829db291ae0c156e54cdfd3dd05e1a361a2ce8d586009c04f94"


def registered(payload):
    plan, reg = prepare.read(HERE/"plan.json"), prepare.read(HERE/"registration.json")
    proto = prepare.read(HERE/"protocol.json")
    require(sha((HERE/"registration.json").read_bytes()) == REG and
            sha((HERE/"plan.json").read_bytes()) == reg["payload"]["plan.json"] and proto == plan["protocol"],
            "different registration")
    train, train_reg = prepare.read(prepare.TRAIN/"plan.json"), prepare.read(prepare.TRAIN/"registration.json")
    require(all(plan[k] == v for k,v in prepare.calibration().items()) and
            all(plan[k] == train[k] for k in ("controller","runtime")) and
            plan["training_payload"] == train_reg["archive_sha256"] and
            all(reg[k] == train_reg[k] for k in ("base_files","base_archive_sha256")), "different historical source")
    edit = prepare.read(prepare.LIVE/"plan.json")
    require(plan["edit_comparison"] == {k:edit[k] for k in ("lower","upper")} and
            plan["inputs"] == prepare.inputs(proto, Fraction(plan["reference_ns_per_target"])), "different scale or inputs")
    require(set(plan["binaries"]) == set(proto["solvers"]) == set(train["binaries"])|{"frontier"} and
            all(plan["binaries"][s] == h for s,h in train["binaries"].items()) and
            plan["binaries"]["frontier"] not in train["binaries"].values() and
            plan["frontier_source_sha256"] == sha((HERE/"frontier.cpp").read_bytes()) and
            all(reg["payload"][k] == sha(v) for k,v in prepare.guest_files().items()), "different ELF or guest files")
    artifacts = {}
    if payload:
        require(sha(payload.read_bytes()) == reg["archive_sha256"], "different guest payload")
        with tarfile.open(payload) as src:
            blobs = {member.name:src.extractfile(member).read() for member in src}
        require({k:sha(v) for k,v in blobs.items()} == reg["payload"], "different payload manifest")
        for name, h in plan["binaries"].items():
            blob = blobs["bin/"+name]
            require(sha(blob) == h, "different solver")
            artifacts[name] = dict(name="Main",mode="exec",data_b64=base64.b64encode(blob).decode())
    return plan, reg, artifacts


def predicted(work, limit, prices):
    if work * Fraction(prices["lower"]) > limit*1_000_000:
        return "timed_out"
    if work * Fraction(prices["upper"]) <= limit*1_000_000:
        return "accepted"
    return "fallback"


def transfer(ample, bounded, prices):
    work = {}
    for trial in ample:
        rep, size, solver, _ = trial["cell"]
        receipt = trial["requests"]["clock"]["receipt"]
        group = (rep,size,solver)
        require(trial["route"] == "accepted" and trial["requests"]["native"]["receipt"]["status"] == AC and
                group not in work, "missing independent ample completion")
        report = receipt["work_measurement"]
        work[group] = report["instructions"] + report["rep_bytes"]
    observations, cells, outcomes = defaultdict(list), Counter(), Counter()
    changed = 0
    for r in bounded:
        rep,size,solver,limit = r["cell"]
        route = predicted(work[rep,size,solver],limit,prices)
        native = r["requests"]["native"]["receipt"]["status"]
        expected = {"accepted":AC,"timed_out":TLE}.get(route)
        name = "deferred" if not expected else ("correct_" if native == expected else "false_")+("ac" if expected == AC else "tle")
        outcomes[name] += 1
        observations[size,solver,limit].append((native,route,name))
        changed += route != r["route"]
    for rows in observations.values():
        native, routes, names = (set(items) for items in zip(*rows))
        require(len(rows)==3, "incomplete bounded triplicate")
        if len(routes)>1:
            cells["mixed_routes"] += 1
        elif len(native)>1:
            cells["deferred_mixed_native" if routes=={"fallback"} else "issued_mixed_native"] += 1
        else:
            cells[next(iter(names))] += 1
    return dict(requests=outcomes,cells=cells,changed_from_actual_route=changed)


def untested_cutoffs(ample, plan):
    """Find all whole-ms false direct decisions unanimous on independent ample observations."""
    samples = defaultdict(list)
    for r in ample:
        _,size,solver,_ = r["cell"]
        native = r["requests"]["native"]["receipt"]["cpu_time_ns"]
        report = r["requests"]["clock"]["receipt"]["work_measurement"]
        samples[size,solver].append((native,report["instructions"]+report["rep_bytes"]))
    result = []
    for (size,solver),pairs in samples.items():
        actual = [Fraction(n,1_000_000) for n,_ in pairs]
        lower = [Fraction(plan["lower"])*w/1_000_000 for _,w in pairs]
        upper = [Fraction(plan["upper"])*w/1_000_000 for _,w in pairs]
        for start,stop,name in ((max(actual),min(lower),"false_tle"), (max(upper),min(actual),"false_ac")):
            # Equality admits AC. The strict upper endpoint excludes an integer stop.
            first, last = max(1,-(-start//1)), -(-stop//1)-1
            if first<=last:
                result.append(dict(size=size,solver=solver,hypothetical_verdict=name,
                                   first_ms=first,last_ms=last,native_ns=[n for n,_ in pairs],
                                   work=[w for _,w in pairs]))
    return result


def replay(payload=None):
    plan,reg,artifacts = registered(payload)
    infra = prepare.read(HERE/"evidence/infrastructure.json")
    training = prepare.read(prepare.TRAIN/"evidence/infrastructure.json")
    require(set(infra)=={"primary","repeat"} and all(len({h[k] for h in [*infra.values(),*training.values()]})==4
                for k in ("boot_sha256","instance_id","boot_disk_id")), "missing or duplicate guest")
    result = {}
    for phase, host in infra.items():
        rows, steal = verified_trials(phase,host,plan,reg,artifacts,evidence=HERE/"evidence",registration_commit=FREEZE,
                                      route=route,statuses=(AC,TLE),request_builder=coin_panel.request)
        bounded = [r for r in rows if r["cell"][-1] != plan["protocol"]["ample_ms"]]
        ample = [r for r in rows if r["cell"][-1] == plan["protocol"]["ample_ms"]]
        bound = summarize(bounded)
        anchor = summarize(ample)
        require(len(bounded)==96 and len(ample)==24,"different registered cells")
        details = {}
        for solver in plan["protocol"]["solvers"]:
            stats = summarize([r for r in bounded if r["cell"][2]==solver])
            details[solver] = {k:stats[k] for k in ("routes","meter_outcomes","hybrid_outcomes","cells","clock_terminations")}
        result[phase] = dict(bounded=bound,ample=anchor,by_solver=details,steal_ticks=steal,
                             ample_unanimous_counterexamples=untested_cutoffs(ample,plan),
                             total_http=bound["http_requests"]+anchor["http_requests"],
                             ample_counter_comparison={k:transfer(ample,bounded,prices)
                                                       for k,prices in (("edit",plan["edit_comparison"]),("coin",plan))})
    return result


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify",action="store_true")
    parser.add_argument("--payload",type=Path)
    args=parser.parse_args()
    result=replay(args.payload)
    if args.verify:
        require(json.loads(json.dumps(result)) == prepare.read(HERE/"results.json"),"different published results")
        print("Verified 240 public minimum-coins trials, including 192 bounded decisions, and all underlying HTTP requests.")
    else:
        print(json.dumps(result,indent=2))
