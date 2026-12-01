"""Compare true worker outcomes with independent completed native controls on the same host."""
from collections import Counter, defaultdict
import argparse
from hashlib import sha256
import json
from pathlib import Path
from live_plan import COMMON, HERE, PHASES, make
from register import encoded

FREEZE="pending"
REGISTRATION="pending"
WORKER="83ee9092c24a29ac73dc3b934e6bffd52e79a82a5e1153f833505ed6b7569437"
AC,WA,TLE="Accepted","Wrong Answer","Time Limit Exceeded"


def load(path, expected):
    b=path.read_bytes()
    if sha256(b).hexdigest()!=expected:
        raise ValueError("hash mismatch for "+str(path))
    return b


def analyze(cases, series):
    out={}
    all_gates=dict(tight_cpu_tle=True,ample_completion=True,middle_stable_agreement=True)
    for solver in sorted({c["solver"] for c in cases}):
        c=next(c for c in cases if c["solver"]==solver)
        success=AC if c["correct"] else WA
        groups={n:series[(solver,n)] for n in (1,80,2000)}
        valid=all(r["status"]==success and r["stdout"]==c["solver_stdout"] and r["cpu_ns"] is not None
                  for r in groups[2000])
        ample=[r["cpu_ns"] for r in groups[2000] if r["status"]==success and r["cpu_ns"] is not None]
        ref=None
        if valid and max(ample)<=80_000_000:ref=success
        if valid and min(ample)>80_000_000:ref=TLE
        tight=all(r["status"]==TLE and r["result"].get("verdict_source")=="cpu_time" for r in groups[1])
        mismatches=sum(r["status"]!=ref for r in groups[80]) if ref is not None else None
        out[solver]=dict(ample_native_cpu_ns=ample,ample_valid=valid,middle_expected=ref,
                         middle_disagreements=mismatches,tight_all_cpu_tle=tight,
                         outcomes={n:dict(Counter(r["status"] for r in group)) for n,group in groups.items()})
        all_gates["tight_cpu_tle"] &= tight
        all_gates["ample_completion"] &= valid
        all_gates["middle_stable_agreement"] &= mismatches in (None,0)
    return dict(criteria=all_gates,by_solver=out)


def replay(payload=None):
    reg=json.loads(load(HERE/"registration.json",REGISTRATION))
    if payload and make(payload)!=reg:raise ValueError("registered bundle differs")
    cases={c["case"]:c for c in reg["cases"]}
    results={}
    ids=set()
    runtime=None
    for phase in PHASES:
        folder=HERE/"evidence"/phase
        cloud=json.loads((folder/"cloud.json").read_bytes())
        s=cloud["settings"]
        if (cloud["phase"]!=phase or cloud["frozen_commit"]!=FREEZE or cloud["registration_sha256"]!=REGISTRATION
                or cloud["archive_sha256"]!=reg["payload_sha256"] or cloud["image"]!=reg["image"]
                or cloud["region"]!=reg["region"] or cloud["deleted_http"]!=404 or cloud["public_invoker"] is not False
                or cloud["unauthenticated_status"] not in (401,403) or s["cpu"] not in ("1","1000m") or not s["gen2"]
                or s["concurrency"]!=1 or s["max_instances"]!=1 or s["startup_cpu_boost"]):
            raise ValueError("unexpected deployment or cleanup")
        ident=json.loads(load(folder/"identity.json",cloud["identity_sha256"]))
        if (ident["service"]!=cloud["service"] or ident["revision"]!=cloud["revision"] or ident["worker_endpoint"]!="/execute"
                or ident["backend"]!="helper" or ident["transport"]!="embedded" or ident["worker_sha256"]!=WORKER
                or ident["panel_sha256"]!=reg["panel_sha256"] or ident["guest_sha256"]!=sha256((HERE/"guest.py").read_bytes()).hexdigest()
                or ident["cpu_normalization"] or ident["short_case_sampling"]):
            raise ValueError("different worker entry point")
        if runtime is not None and runtime!=ident["runtime_sha256"]:raise ValueError("runtime differs")
        runtime=ident["runtime_sha256"]
        for uid in (cloud["service_uid"],cloud["revision_uid"],ident["instance_uuid"]):
            if not uid or uid in ids:raise ValueError("duplicate service or worker identity")
            ids.add(uid)
        rows=list(map(json.loads,load(folder/"trials.jsonl",cloud["journal_sha256"]).splitlines()))
        if len(rows)!=cloud["rows"] or len(rows)!=len(reg["orders"][phase]):raise ValueError("incomplete execution journal")
        series=defaultdict(list)
        for ordinal,((name,rep),row) in enumerate(zip(reg["orders"][phase],rows),1):
            c=cases[name];res=row["result"]
            if ((row["case"],row["rep"],row["ordinal"])!=(name,rep,ordinal)
                    or any(row[k]!=v for k,v in ident.items()) or any(row[k]!=c[k] for k in ("body_sha256","program_sha256","input_sha256"))
                    or row["status"]!=res["status"] or row["cpu_ns"]!=res.get("cpu_time_ns")
                    or row["stdout_sha256"]!=sha256(row["stdout"].encode()).hexdigest() or row["elapsed_ns"]<=0
                    or any(k.startswith("work_measurement") for k in res)):
                raise ValueError("unmatched execute response")
            if row["status"] in (AC,WA) and row["stdout"]!=c["solver_stdout"]:
                raise ValueError("unexpected completed output")
            series[(c["solver"],c["limit_ms"])].append(row)
        results[phase]=dict(cpu_model=ident["cpu_model"],rows=len(rows),**analyze(list(cases.values()),series))
    return results


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--payload",type=Path)
    cli.add_argument("--write",action="store_true")
    args=cli.parse_args()
    data=encoded(replay(args.payload))
    path=HERE/"results.json"
    if args.write:path.write_bytes(data)
    elif data!=path.read_bytes():raise SystemExit("report differs")
    print("Verified native public worker responses, identity and cleanup.")
