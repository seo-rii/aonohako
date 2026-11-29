"""Replay the prospective public deadline probes with their independent native controls."""
import argparse
import base64
from collections import Counter
import json
from pathlib import Path
import tarfile

import cutoffs
from panel import AC, TLE, route
from receipt_checks import summarize, verified_trials
import coin_panel

HERE, read, require, sha = cutoffs.HERE, cutoffs.read, cutoffs.require, cutoffs.sha
FREEZE = "788230ecac0ac084e357801c3cc507ff3ad93b06"
REG = "923f07ada343f17995ea3e153363987d79118e8a348680197a4ed5c3d9873efa"


def registered(payload=None):
    plan, parent = cutoffs.derive()
    reg = read(HERE/"registration.json")
    require(sha((HERE/"registration.json").read_bytes()) == REG and plan == read(HERE/"plan.json") and
            sha((HERE/"plan.json").read_bytes()) == reg["payload"]["plan.json"] and
            all(parent[k] == reg[k] for k in ("base_files","base_archive_sha256")), "different freeze or source")
    artifacts = {}
    if payload:
        require(sha(payload.read_bytes()) == reg["archive_sha256"], "different overlay")
        with tarfile.open(payload) as src:
            entries = {m.name:src.extractfile(m).read() for m in src}
        require({k:sha(v) for k,v in entries.items()} == reg["payload"], "different member digests")
        for solver,digest in plan["binaries"].items():
            binary = entries["bin/"+solver]
            require(sha(binary) == digest, "different ELF")
            artifacts[solver] = dict(name="Main",mode="exec",data_b64=base64.b64encode(binary).decode())
    return plan,reg,artifacts


def probe(rows, center, ms):
    chosen = [r for r in rows if r["cell"][1:] == [center["size"], center["solver"], ms]]
    require(sorted(r["cell"][0] for r in chosen) == [0,1,2], "incomplete cutoff triplicate")
    observed, controls, routes, stops = [], Counter(), Counter(), Counter()
    for row in sorted(chosen,key=lambda r:r["cell"][0]):
        arms = row["requests"]
        native,clock = arms["native"]["receipt"], arms["clock"]["receipt"]
        source = clock["work_measurement_execution"]["termination_source"]
        choice = row["route"]
        wrong = ((choice == "accepted" and native["status"] == TLE) or
                 (choice == "timed_out" and native["status"] == AC))
        observed.append(dict(rep=row["cell"][0],native=native["status"],native_cpu_ns=native["cpu_time_ns"],
                             clock=clock["status"],route=choice,source=source,
                             fallback=arms["fallback"]["receipt"]["status"] if "fallback" in arms else None,
                             direct_error=("false_ac" if choice == "accepted" else "false_tle") if wrong else None))
        controls[native["status"]] += 1
        routes[choice] += 1
        stops[source] += 1
    errors = Counter(r["direct_error"] for r in observed if r["direct_error"])
    return dict(ms=ms,probes=observed,routes=routes,native=controls,clock_terminations=stops,direct_errors=errors,
                mixed_native=len(controls)>1,all_three_match_hypothesis=errors[center["hypothesis"]]==3)


def replay(payload=None):
    plan,reg,artifacts = registered(payload)
    historical = cutoffs.original["replay"]()
    require(json.loads(json.dumps(historical)) == read(cutoffs.ORIGINAL/"results.json"), "source observations changed")
    hosts = read(HERE/"evidence/infrastructure.json")
    prior = read(cutoffs.ORIGINAL/"evidence/infrastructure.json")
    require(set(hosts) == set(prior) == {"primary","repeat"} and
            all(len({host[field] for host in [*hosts.values(),*prior.values()]}) == 4
                for field in ("instance_id","boot_disk_id","boot_sha256")), "new independent guests required")
    by_phase,centers = {},{}
    proto = plan["protocol"]
    for stage,host in hosts.items():
        rows,steal = verified_trials(stage,host,plan,reg,artifacts,evidence=HERE/"evidence",registration_commit=FREEZE,
                                     route=route,statuses=(AC,TLE),request_builder=coin_panel.request)
        ample = [r for r in rows if r["cell"][-1] == proto["ample_ms"]]
        bounded = [r for r in rows if r["cell"][-1] != proto["ample_ms"]]
        require(len(bounded) == 36 and len(ample) == 12 and all(r["route"] == "accepted" and
                r["requests"]["native"]["receipt"]["status"] == AC for r in ample),"registered ample controls")
        bound,anchor = summarize(bounded),summarize(ample)
        targeted = {}
        for center in proto["centers"]:
            key = center["size"]+"/"+center["solver"]
            ms = center["limit_ms"]
            targets = {str(l):probe(bounded,center,l) for l in (ms-1,ms,ms+1)}
            targeted[key] = targets
            centers.setdefault(key,{})[stage] = targets[str(ms)]
        by_phase[stage] = dict(bounded=bound,ample=anchor,targeted=targeted,steal_ticks=steal,
                               total_http=bound["http_requests"]+anchor["http_requests"])
    summary = {}
    for center in proto["centers"]:
        key = center["size"]+"/"+center["solver"]
        observations = centers[key]
        hypothesis = center["hypothesis"]
        summary[key] = dict(limit_ms=center["limit_ms"],hypothesis=hypothesis,
                            matching_paired_direct_errors=sum(o["direct_errors"][hypothesis] for o in observations.values()),
                            native_mixed_on=sorted(k for k,o in observations.items() if o["mixed_native"]),
                            confirmed_on_both_boots=all(o["all_three_match_hypothesis"] for o in observations.values()))
    return dict(centers=summary,phases=by_phase)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--payload",type=Path)
    parser.add_argument("--verify",action="store_true")
    args = parser.parse_args()
    result = replay(args.payload)
    if args.verify:
        require(json.loads(json.dumps(result)) == read(HERE/"results.json"),"different published results")
        print("Verified all 96 prospective shortest-path cutoff trials and source panel.")
    else:
        print(json.dumps(result,indent=2))
