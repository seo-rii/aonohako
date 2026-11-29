"""Verify seven paired public trials at every registered nominal deadline on each guest."""
import argparse
import base64
from collections import Counter
from fractions import Fraction
import json
from pathlib import Path
import sys
import tarfile

import prepare
from prepare import COIN, read, sha
sys.path.append(str(COIN))
sys.path.append(str(COIN.parent/"gce-v13-edit-live"))
import coin_panel
from panel import AC, TLE, route
from receipt_checks import require, verified_trials

HERE = Path(__file__).resolve().parent
FREEZE = "5fff75b9ac7dcbe47ccb4ad782fdb3b4863f7186"
REG = "320d94aaf524d2bb72c790f82302aa884bd55e3c6c9eff0c39ac6cf81f89ad9b"


def registered(payload):
    plan, reg = read(HERE/"plan.json"), read(HERE/"registration.json")
    require(sha((HERE/"registration.json").read_bytes()) == REG and
            sha((HERE/"plan.json").read_bytes()) == reg["payload"]["plan.json"] and plan == prepare.restricted(),
            "different source registration, policies or cutoffs")
    previous = read(COIN/"registration.json")
    require(all(reg[k]==previous[k] for k in ("base_archive_sha256","base_files")) and
            all(v == previous["payload"][k] for k,v in reg["payload"].items() if k!="plan.json"),
            "different public worker or submission")
    case = read(COIN/"results.json")["repeat"]["ample_unanimous_counterexamples"]
    require(len(case)==1 and case[0]["size"]==plan["protocol"]["target"] and case[0]["solver"]=="accumulator"
            and case[0]["first_ms"]==case[0]["last_ms"]==17 and case[0]["hypothetical_verdict"]=="false_tle",
            "different selection evidence")
    archive = COIN/"evidence/repeat.tar.gz"
    require(sha(archive.read_bytes()) == "2fd869ce680430ebc407ccfd3599f6c1eb9a9d63fc620e499a1ac384501254e3", "different prior selection archive")
    with tarfile.open(archive) as src:
        previous = [r for r in map(json.loads,src.extractfile("output/trials.jsonl"))
                    if r["cell"][1:]==[plan["protocol"]["target"],"accumulator",3000]]
    prior_pairs = []
    for row in sorted(previous,key=lambda r:r["cell"][0]):
        native,clock = (row["requests"][k]["receipt"] for k in ("native","clock"))
        work = clock["work_measurement"]
        require(row["route"]=="accepted" and native["status"]==clock["status"]==AC and work["complete"],
                "prior selection requires actual ample completions")
        prior_pairs.append((native["cpu_time_ns"],work["instructions"]+work["rep_bytes"]))
    require(prior_pairs == list(zip(case[0]["native_ns"],case[0]["work"],strict=True)) and len(prior_pairs)==3 and
            all(n<=17_000_000<w*Fraction(plan["lower"]) for n,w in prior_pairs),"different prior 17 ms witness")
    artifacts = {}
    if payload:
        require(sha(payload.read_bytes())==reg["archive_sha256"], "different supplied overlay")
        with tarfile.open(payload) as source:
            files={m.name:source.extractfile(m).read() for m in source}
        require({k:sha(v) for k,v in files.items()}==reg["payload"],"invalid payload hashes")
        for solver, h in plan["binaries"].items():
            blob = files["bin/"+solver]
            require(sha(blob)==h,"different source ELF")
            artifacts[solver]=dict(name="Main",mode="exec",data_b64=base64.b64encode(blob).decode())
    return plan,reg,artifacts


def compare(rows, repetitions):
    by_limit = {}
    for row in rows:
        rep, _, _, limit = row["cell"]
        calls = row["requests"]
        native = calls["native"]["receipt"]
        clock = calls["clock"]["receipt"]
        fallback = calls.get("fallback")
        final = fallback["receipt"] if fallback else clock
        samples = by_limit.setdefault(limit, {})
        require(rep not in samples,"duplicate repetition")
        samples[rep] = dict(native=native["status"], native_cpu_ns=native["cpu_time_ns"],
                            clock=clock["status"],clock_cpu_ns=clock["cpu_time_ns"],
                            source=clock["work_measurement_execution"]["termination_source"],
                            route=row["route"], final=final["status"],
                            fallback_cpu_ns=final["cpu_time_ns"] if fallback else None)
    results = {}
    for limit, samples in sorted(by_limit.items()):
        require(set(samples)==set(range(repetitions)), "incomplete cutoff")
        ordered = [samples[i] for i in range(repetitions)]
        n = len(ordered)
        direct_errors = sum(s["route"]=="timed_out" and s["native"]==AC for s in ordered)
        false_acs = sum(s["route"]=="accepted" and s["native"]==TLE for s in ordered)
        inflight = sum(s["route"]=="timed_out" and s["source"]=="durante_work_clock" for s in ordered)
        native = Counter(s["native"] for s in ordered)
        actual = [s["native_cpu_ns"] for s in ordered]
        cost = sum(s["clock_cpu_ns"]+(s["fallback_cpu_ns"] or 0) for s in ordered)
        results[str(limit)] = dict(native=native, routes=Counter(s["route"] for s in ordered),
            in_flight_timeouts=inflight, actual_false_tle=direct_errors, actual_false_ac=false_acs,
            mixed_native=len(native)>1, unanimous_false_tle=direct_errors==inflight==n,
            final_matches=sum(s["final"]==s["native"] for s in ordered),
            native_min_ns=min(actual),native_max_ns=max(actual),http_requests=2*n+sum(s["route"]=="fallback" for s in ordered),
            total_hybrid_over_native_cpu=str(Fraction(cost,sum(actual))), samples=ordered)
    return results


def replay(payload=None):
    plan, reg, artifacts = registered(payload)
    hosts = read(HERE/"evidence/infrastructure.json")
    previous = read(COIN/"evidence/infrastructure.json")
    require(set(hosts)=={"primary","repeat"} and all(len({v[k] for v in [*hosts.values(),*previous.values()]})==4
            for k in ("instance_id","boot_disk_id","boot_sha256")), "guests overlap or missing")
    result = {}
    for phase,host in hosts.items():
        rows,steal = verified_trials(phase,host,plan,reg,artifacts,evidence=HERE/"evidence",registration_commit=FREEZE,
                                     route=route,statuses=(AC,TLE),request_builder=coin_panel.request)
        cutoffs=compare(rows,plan["protocol"]["repetitions"])
        require(set(map(int,cutoffs))==set(plan["protocol"]["limits_ms"]), "missing deadline")
        result[phase] = dict(trials=len(rows), http_requests=sum(v["http_requests"] for v in cutoffs.values()),
                             cutoffs=cutoffs, unanimous_at_17ms=cutoffs["17"]["unanimous_false_tle"], steal_ticks=steal)
    return result


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--verify",action="store_true")
    p.add_argument("--payload",type=Path)
    args=p.parse_args()
    result=replay(args.payload)
    if args.verify:
        require(json.loads(json.dumps(result))==read(HERE/"results.json"),"different verified results")
        print("Verified 56 real coin cutoff trials, all native controls and conditional fallbacks.")
    else:
        print(json.dumps(result,indent=2))
