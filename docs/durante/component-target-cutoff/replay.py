"""Verify both SDK outcomes using raw HTTP responses and independent rational arithmetic."""
from collections import Counter, defaultdict
from fractions import Fraction
import gzip
from hashlib import sha256
import json
from pathlib import Path
from statistics import median

SDK = "49cdf1287f4ec24848fc35712d86d038c50bc105"
FACTOR = Fraction(226406048977406677027924363695616000,237182194276498343776826736987987937)
PAGE = Fraction(13_852_773, 9_344)
def digest(data):
    return sha256(data).hexdigest()


def get(p):
    return json.loads(p.read_bytes())


def from_stream(sse):
    terminal = []
    output = []
    for frame in sse.replace("\r\n","\n").strip().split("\n\n"):
        lines = frame.splitlines()
        names = [line[6:].strip() for line in lines if line.startswith("event:")]
        if not names:
            continue
        assert len(names) == 1
        obj = json.loads("\n".join(line[5:].lstrip(" ") for line in lines if line.startswith("data:")))
        if names[0] == "result":
            terminal.append(obj)
        elif names[0] == "log" and obj.get("stream") == "stdout":
            output.append(obj["chunk"])
    assert len(terminal) == 1
    term, = terminal
    if output and "stdout" not in term:
        term["stdout"] = "".join(output)
    return term


def replay(directory, reference):
    manifest = get(directory / "evidence-sha256.json")
    for filename, wanted in manifest.items():
        assert digest((directory / filename).read_bytes()) == wanted
    plan = get(directory/"protocol.json")
    assert plan["sdk_commit"] == SDK and plan["clock"] == "component-target-v1"
    assert digest(reference.read_bytes()) == plan["reference_sha256"] == "04f032c5bfc667b4a39354afc127634d036326e9aafa0e90167eaadcc793b218"
    fixed = get(reference)["medians"]
    assert len(fixed) == 24 and len(plan["spec"]["gce_cpu_ns"]) == 7
    assert median(plan["spec"]["gce_cpu_ns"]) == plan["spec"]["gce_median_ns"] == 161281000
    limits = {"A": (1,50), "B": (6000,12000)}
    assert set(plan["scenarios"]) == set(limits)
    for p,(common,raw) in limits.items():
        assert plan["scenarios"][p]["common_ms"] == common and plan["scenarios"][p]["guard_ms"] == raw
    ws= get(directory/"enrollment.json")
    deleted=get(directory/"independent-deletion.json")
    ids=[w["instance"] for w in ws]
    assert len(ws)==len(deleted)==len(set(ids))==5
    for i,(w,d) in enumerate(zip(ws,deleted,strict=True)):
        assert w["slot"]==d["slot"]==i and w["freeze"]==SDK
        assert w["service"]==d["name"] and w["uid"]==d["uid"] and d["deleted_http"]==404
        assert len(w["revisions"])==1 and d["revisions"]==[dict(w["revisions"][0],deleted_http=404)]
        assert w["unauthenticated_status"] in (401,403) and w["absent_before"]
        assert w["settings"]==dict(cpu="1",memory="2Gi",boost=False,gen2=True,concurrency=1,max_instances=1,operator_profile="standard-v1")
        install=w["install"]
        assert install["server_sha256"]==plan["server_sha256"] and install["pinned_cpu"]==min(install["available_affinity"])
        assert all(install[k]==plan[q] for k,q in (("runtime_sha256","runtime_bundle_sha256"),("panel_sha256","panel_sha256")))
    p=directory/"http.jsonl"
    wire=p.read_bytes() if p.exists() else gzip.decompress((directory/"http.jsonl.gz").read_bytes())
    controls={}
    paths=Counter()
    targets=defaultdict(lambda: defaultdict(list))
    kinds=defaultdict(Counter)
    last = {}
    for i,line in enumerate(wire.splitlines(),1):
        row=json.loads(line)
        phase,slot,path=row["phase"],row["slot"],row["path"]
        raw=row["response_body"].encode()
        assert digest(raw)==row["response_sha256"] and row["ordinal"]==i and row["response_instance"]==ids[slot]
        paths[phase,path]+=1
        if path=="/internal/worker-instance":
            assert row["expected_instance"] is None and row["http_status"]==204 and not raw
            last[phase,slot]=path
            continue
        assert row["expected_instance"]==ids[slot] and row["http_status"]==200
        assert (phase,slot) in last
        last[phase,slot]=path
        if path=="/internal/clock-probes":
            payload=json.loads(raw); pairs=payload["component_probes"]; totals=payload["probes"]
            assert payload["runtime_profile"]=="standard-v1" and payload["thp_disabled"]==1 and payload["pypy_nursery_bytes"]==4194304
            assert payload["reference_sha256"]=="59509e48287d0eefed16f42d13f1fd24bac33166625876ae6d19d60cb369071b"
            assert set(pairs)==set(totals)==set(fixed) and (phase,slot) not in controls
            for key,rows in pairs.items():
                assert len(rows)==3 and [r["user_ns"]+r["system_ns"] for r in rows]==totals[key]
            rates=[]
            for field in ("user_ns","system_ns"):
                finite=sorted(Fraction(fixed[k][field],v) for k,rows in pairs.items() if (v:=median(r[field] for r in rows))>0)
                assert len(finite)>=13
                rates.append((finite[11]+finite[12])/2)
            controls[phase,slot]=rates
            continue
        assert path=="/execute" and row["request_sha256"]==plan["scenarios"][phase]["wire_sha256"]
        assert row["stdin_sha256"]==plan["spec"]["input_sha256"] and row["expected_stdout_sha256"]==plan["spec"]["expected_sha256"]
        result=from_stream(row["response_body"])
        assert result==row["terminal"] and not (set(result)&{"cpu_time_normalization","cpu_time_sampling","work_measurement","raw_cpu_time_ns"})
        assert not any(k.startswith("work_measurement") for k in result)
        audit=result["cpu_accounting"]
        user=audit["wait_user_ns"]-audit["rusage_baseline_user_ns"];syscpu=audit["wait_system_ns"]-audit["rusage_baseline_system_ns"]
        assert min(user,syscpu)>=0 and audit["selected_source"]=="wait_rusage" and user+syscpu==audit["wait_target_ns"]==result["cpu_time_ns"]
        assert audit["rusage_baseline_ns"]==audit["rusage_baseline_user_ns"]+audit["rusage_baseline_system_ns"]
        userprice,sysprice=controls[phase,slot]
        if result["status"]=="Time Limit Exceeded":
            assert result["verdict_source"]=="cpu_time" and result["reason"]=="cpu time limit exceeded"
            assert result["cpu_time_ns"]>limits[phase][1]*1_000_000
            val=userprice*user
        else:
            assert result["status"]=="Accepted" and result["exit_code"]==0 and result["verdict_source"]=="stdout"
            assert digest(result["stdout"].encode())==row["stdout_sha256"]==plan["spec"]["expected_sha256"]
            assert result["cpu_time_ns"]<=limits[phase][1]*1_000_000
            minor=min(audit["wait_minor_faults"],Fraction(audit["wait_max_rss_kb"],4))
            val=userprice*user+max(0,sysprice*syscpu-PAGE*minor)
        kinds[phase][result["status"]]+=1
        assert row["rep"]==len(targets[phase][slot])
        targets[phase][slot].append(val)
    decisions=get(directory/"decisions.json"); summary={}
    assert [d["phase"] for d in decisions]==["A","B"]
    for d in decisions:
        phase=d["phase"]
        assert paths[phase,"/execute"]==15 and paths[phase,"/internal/clock-probes"]==5
        assert d["instances"]==ids and d["launches"]==15 and d.get("restarts",0)==0
        assert all(len(targets[phase][i])==3 for i in range(5))
        bound=sorted(median(targets[phase][i]) for i in range(5))[1]*FACTOR
        if kinds[phase]["Time Limit Exceeded"]:
            if bound>limits[phase][0]*1_000_000:
                assert d["status"]=="Time Limit Exceeded" and not d["within_limit"]
                assert d["reference_cpu_ns"] is None and Fraction(*d["reference_cpu_lower_bound_ns"])==bound
            else:
                assert d["status"]=="Unavailable"
        else:
            assert d["status"]=="Accepted" and d["within_limit"] and d["reference_cpu_lower_bound_ns"] is None
            assert Fraction(*d["reference_cpu_ns"])==bound<=limits[phase][0]*1_000_000
        if d["status"] != "Unavailable":
            assert all(last[phase,i]=="/internal/worker-instance" for i in range(5))
        summary[phase]={"status":d["status"],"terminal_counts":dict(kinds[phase]),"cpu_value_ns":bound.as_integer_ratio(),
                        "reference_cpu_ns":d.get("reference_cpu_ns"),"reference_cpu_lower_bound_ns":d.get("reference_cpu_lower_bound_ns"),
                        "gce_error_pct":float(100*(bound/plan["spec"]["gce_median_ns"]-1)) if d.get("reference_cpu_ns") else None}
    return {"scenarios":summary,"deleted_services":len(ws),"deleted_revisions":len(deleted),"http_paths":{p:{k:paths[p,k] for k in ("/internal/worker-instance","/internal/clock-probes","/execute")} for p in limits}}


if __name__ == "__main__":
    folder = Path(__file__).resolve().parent
    reference = folder.parents[2] / "python/aonohako/component_reference.json"
    print(json.dumps(replay(folder / "evidence", reference), indent=2, sort_keys=True))
