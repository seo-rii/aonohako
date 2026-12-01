"""Compare true worker outcomes with independent completed native controls on the same host."""
from collections import Counter, defaultdict
import argparse
from hashlib import sha256
import json
from pathlib import Path
from live_plan import HERE, PHASES, make
from register import encoded

FREEZE="75c43baa669e5fa1b78175997313c5f118e0c978"
REGISTRATION="da522dc255fed34c712993fc7beccb1160dcf7e0899461b16f52c7d2b4095a71"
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


def pair_middle_controls(cases, series):
    disagreements = []
    compared = 0
    for case in cases:
        if case["limit_ms"] != 80:
            continue
        solver = case["solver"]
        success = AC if case["correct"] else WA
        controls = {r["rep"]: r for r in series[solver, 2000]}
        for trial in series[solver, 80]:
            control = controls[trial["rep"]]
            if control["status"] != success or control["cpu_ns"] is None:
                continue
            expected = TLE if control["cpu_ns"] > 80_000_000 else success
            compared += 1
            if trial["status"] != expected:
                disagreements.append(dict(solver=solver, rep=trial["rep"], ample_cpu_ns=control["cpu_ns"],
                                          expected=expected, observed=trial["status"]))
    return dict(compared=compared, agreements=compared-len(disagreements), disagreements=disagreements)


def setup_failures(reg, ids):
    root = HERE / "attempt1"
    registered = "851b4029331ef6013df7104cfe0ad691166d0bbdae655c43a16c274fed797363"
    before = json.loads(load(root / "registration.json", registered))
    for field in ("cases", "orders", "image", "region"):
        if before[field] != reg[field]:
            raise ValueError("changed retry request or platform")
    results = {}
    for phase in PHASES:
        path = root / "evidence" / phase
        cloud = json.loads((path / "cloud.json").read_bytes())
        ident = json.loads(load(path / "identity.json", cloud["identity_sha256"]))
        rows = [json.loads(line) for line in load(path / "trials.jsonl", cloud["journal_sha256"]).splitlines()]
        if (cloud["registration_sha256"] != registered or cloud["archive_sha256"] != before["payload_sha256"]
                or cloud["frozen_commit"] != "b8e0eb94c81ed188ca3549d87eb7ccf9eda82cae"
                or cloud["image"] != before["image"] or cloud["deleted_http"] != 404
                or ident["instance_uuid"] in ids or ident["service"] != cloud["service"]
                or ident["revision"] != cloud["revision"] or ident["worker_sha256"] != WORKER
                or len(rows) != len(before["orders"][phase]) or cloud["rows"] != len(rows)):
            raise ValueError("incomplete first enrollment")
        ids.add(ident["instance_uuid"])
        for ordinal, (r, expected) in enumerate(zip(rows, before["orders"][phase]), 1):
            if (r["status"] != "Container Initialization Failed" or r["result"]["status"] != r["status"]
                    or "permission denied" not in r["result"].get("reason", "")
                    or [r["case"], r["rep"]] != expected or r["ordinal"] != ordinal
                    or any(r[k] != v for k, v in ident.items())):
                raise ValueError("unexpected first-enrollment result")
        results[phase] = dict(rows=len(rows), setup_failures=len(rows), deleted_http=cloud["deleted_http"])
    return results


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
            if (res.get("cpu_accounting", {}).get("selected_source") != "wait_rusage"
                    or res["cpu_accounting"].get("wait_target_ns") != row["cpu_ns"]):
                raise ValueError("unexpected worker CPU clock")
            if row["status"] == TLE and (res.get("verdict_source") != "cpu_time"
                    or row["cpu_ns"] <= c["limit_ms"] * 1_000_000):
                raise ValueError("timeout without a crossed CPU deadline")
            series[(c["solver"],c["limit_ms"])].append(row)
        results[phase]=dict(cpu_model=ident["cpu_model"],rows=len(rows),**analyze(list(cases.values()),series))
        results[phase]["same_repetition_80ms"] = pair_middle_controls(cases.values(), series)
    results["attempt1"] = setup_failures(reg, ids)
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
