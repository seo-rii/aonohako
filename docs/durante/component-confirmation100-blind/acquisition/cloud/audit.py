from collections import defaultdict
from fractions import Fraction as F
from hashlib import sha256
from io import BytesIO
from statistics import median
import gzip
import json
from pathlib import Path
import sys

from common import ASSETS, D, DATA, S, WATCHDOG_MS, get, h, save, wire
sys.path.insert(0,str(S/"sdk/python"))
from aonohako.http_fleet import _terminal

import fixed_price

MULTIPLIER=F(226406048977406677027924363695616000,237182194276498343776826736987987937)*F(39,40)
PAGE_NS=F(13852773,9344)

def fit(payload):
    ref_file=S/"sdk/python/aonohako/component_reference.json"
    assert h(ref_file.read_bytes())=="04f032c5bfc667b4a39354afc127634d036326e9aafa0e90167eaadcc793b218"
    refs=get(ref_file)["medians"]
    assert payload["runtime_profile"]=="standard-v1" and payload["thp_disabled"]==1 and payload["pypy_nursery_bytes"]==4194304
    signals=payload["component_probes"]; assert set(refs)==set(signals)==set(payload["probes"]) and len(refs)==24
    rates=[]
    for key in ("user_ns","system_ns"):
        ratios=[]
        for n,ctrl in signals.items():
            assert len(ctrl)==3 and [c["user_ns"]+c["system_ns"] for c in ctrl]==payload["probes"][n]
            t=median(c[key] for c in ctrl)
            if t:ratios.append(F(refs[n][key],t))
        assert len(ratios)>=13
        a,b=sorted(ratios)[11:13];rates.append((a+b)/2)
    return tuple(rates)

def price(a,rate,target):
    user=a["wait_user_ns"]-a["rusage_baseline_user_ns"]
    sys_=a["wait_system_ns"]-a["rusage_baseline_system_ns"]
    assert min(user,sys_)>=0 and user+sys_==a["wait_target_ns"] and a["rusage_baseline_ns"]==a["rusage_baseline_user_ns"]+a["rusage_baseline_system_ns"]
    faults=a["wait_minor_faults"]
    if target:
        assert a['wait_target_minor_faults']==faults-a['minor_faults_baseline']>=0
        faults=a['wait_target_minor_faults']
    credit=PAGE_NS*min(faults,F(a['wait_max_rss_kb'],4))
    return rate[0]*user+max(0,rate[1]*sys_-credit)

def inspect(folder,order,meta,*,compact=True):
    workers=get(folder/"enrollment.json"); deleted=get(folder/"independent-deletion.json")
    assert len(workers)==len({w["instance"] for w in workers})==len({w["service"] for w in workers})==len({w["uid"] for w in workers})==5
    inst=[w["instance"] for w in workers]
    for slot,(w,d) in enumerate(zip(workers,deleted,strict=True)):
        assert w["slot"]==d["slot"]==slot and w["absent_before"] and w["unauthenticated_status"] in (401,403)
        assert w["install"]["server_sha256"]==ASSETS["server"] and w["install"]["runtime_sha256"]==ASSETS["runtime"] and w["install"]["panel_sha256"]==ASSETS["panel"]
        assert (w["service"],w["uid"])==(d["name"],d["uid"]) and d["deleted_http"]==404
        rev,=w["revisions"]
        assert d["revisions"]==[dict(rev,deleted_http=404)] and w["settings"]==dict(cpu="1",memory="2Gi",boost=False,gen2=True,concurrency=1,max_instances=1,operator_profile="standard-v1")
    decisions=get(folder/"block-decisions.json");assert [d["case"] for d in decisions]==order
    probes={};rates={};paths=defaultdict(list);runs=defaultdict(lambda:defaultdict(list));bad=defaultdict(list)
    digest=sha256();count=0;target_count=0;exact_outputs=0
    with gzip.open(folder/"http.jsonl.gz","rb") as f:
        for i,line in enumerate(f,1):
            digest.update(line);count+=1;r=json.loads(line);s=r["slot"];phase=r["phase"];path=r["path"]
            assert i==r["ordinal"] and r["elapsed_ns"]>0
            assert phase in order
            paths[phase,s].append(path)
            assert path in ("/execute","/internal/worker-instance","/internal/clock-probes")
            if path=="/execute":target_count+=1
            if r.get("transport_error") or r.get("response_instance")!=inst[s] or r.get("http_status") not in (200,204):
                bad[phase].append((s,i));continue
            assert r["expected_instance"]==(None if path=="/internal/worker-instance" else inst[s])
            body=r.get("response_body","").encode()
            assert h(body)==r["response_sha256"]
            if path=="/internal/worker-instance":
                assert r["http_status"]==204
                continue
            assert r["http_status"]==200
            if path=="/internal/clock-probes":
                assert phase==order[0] and s not in rates and json.loads(body)==r["body"]
                probes[s]=r["body"]["probes"]
                rates[s]=fit(r["body"]);continue
            assert r["raw_limit_ms"] == WATCHDOG_MS
            case=meta[phase];assert case["request_sha256"]==r["request_sha256"] and r["stdin_sha256"]==case["input_sha256"] and r["expected_stdout_sha256"]==case["expected_sha256"]
            t=_terminal(BytesIO(body))
            assert all(t[k]==v for k,v in r["terminal"].items())
            if t["status"]!="Accepted" or t.get("stdout") is None or h(t["stdout"].encode())!=case["expected_sha256"]:
                bad[phase].append((s,i));continue
            assert r["output_matches_oracle"] and h(t["stdout"].encode())==r["stdout_sha256"] and len(t["stdout"].encode())==r["stdout_bytes"]
            assert t["verdict_source"]=="stdout" and t["exit_code"]==0 and not t.get("stdout_truncated")
            a=t["cpu_accounting"]
            assert a["wait_target_ns"]==t["cpu_time_ns"]>0 and a["selected_source"]=="wait_rusage"
            exact_outputs+=1
            runs[phase][s].append(a)
    brack="/internal/worker-instance"
    cases={}
    for name,d in zip(order,decisions,strict=True):
        row=dict(status=d["status"],launches=d["launches"])
        cases[name]=row
        if d["status"]!="Accepted": continue
        assert not bad[name] and not bad["warmup"]
        worker_medians=[[],[],[]]
        for slot in range(5):
            expected=[brack]
            if name==order[0]: expected.append("/internal/clock-probes")
            expected.extend(["/execute"]*3+[brack])
            assert paths[name,slot]==expected, (name,slot,paths[name,slot])
            aa=runs[name][slot]; assert len(aa)==3
            worker_medians[0].append(median(price(a,rates[slot],True) for a in aa))
            worker_medians[1].append(median(a['wait_target_ns'] for a in aa))
            memory=[]
            for a in aa:
                raw=a['wait_target_ns']; rss=a['wait_max_rss_kb']; anon=a.get('sampled_anon_rss_peak_kb',0)
                assert raw>0 and rss>=0 and anon>=0 and (rss or not anon)
                memory.append(F(raw*min(anon,rss),rss) if rss else F(0))
            worker_medians[2].append(median(memory))
        assert d["launches"]==15 and d["instances"]==inst and d["within_limit"] and d["restarts"]==0 and d["clock"]=="component-startup-v1"
        a2,a3=sorted(worker_medians[0])[1:3]; raw=sorted(worker_medians[1])[1]; m2=sorted(worker_medians[2])[1]
        lang=meta[name]['language']; runtime=fixed_price.RUNTIME[lang]
        boot=fixed_price.observed_boot(probes,runtime) if runtime else None
        predicted=fixed_price.price(raw,a2,a3,m2,lang,boot)
        assert predicted==F(*d["reference_cpu_ns"]), (name,predicted,d["reference_cpu_ns"])
        row.update(predicted_ns=predicted.as_integer_ratio(),raw_ns=raw,boot_ns=boot.as_integer_ratio() if boot else None)
    result=dict(receipts=count,targets=target_count,matching_stdout=exact_outputs,services_deleted=5,revisions_deleted=5,
                journal_sha256=digest.hexdigest(),completed=sum(v["status"]=="Accepted" for v in cases.values()),cases=cases,
                rates=[dict(user=rates[s][0].as_integer_ratio(),system=rates[s][1].as_integer_ratio()) for s in sorted(rates)])
    if compact:
        save("warmup.json",dict(cold_public_judge=order[0],calibrated_slots=len(rates),controls_per_slot=24))
        save("audit.json",result)
        with gzip.GzipFile(filename="",fileobj=(folder/"compact.json.gz").open("wb"),mode="wb",mtime=0) as out:
            out.write(wire(dict(rates=result["rates"],runs=runs))+b"\n")
    return result

if __name__=="__main__":
    meta=get(DATA/"manifest.json")["cases"]
    items=meta.values() if isinstance(meta,dict) else meta
    r=inspect(D,get(D/"verified-inputs.json")["case_order"],{c["case_id"]:c for c in items})
    print(f"Independently audited {r['receipts']} raw HTTP receipts; {r['matching_stdout']} matching stdout, {r['completed']}/{len(r['cases'])} completed decisions, five services and revisions 404.")
