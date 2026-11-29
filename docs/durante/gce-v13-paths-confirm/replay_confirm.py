"""Verify single-call graph responses, CPU1 attempt traces and independently paired verdicts."""
import argparse
import base64
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
from statistics import median
import sys
import tarfile

import prepare_confirm as make
sys.path.append(str(make.HERE.parent/"gce-v13-coin-live"))
from confirm_panel import attempts, ordinary, schedule
from receipt_checks import checks, require

HERE, sha, read = make.HERE, make.sha, make.read
FREEZE = "939b1bdf062bbbbad01b3e7d312e0fc8455e8ec9"
REG = "2c23cdceed75e373ff8e272181dab678dad687815d933fc85fb6d9df12cfae39"


def registered(payload):
    plan,parent = make.derive()
    reg = read(HERE/"registration.json")
    require(sha((HERE/"registration.json").read_bytes()) == REG and plan == read(HERE/"plan.json") and
            sha((HERE/"plan.json").read_bytes()) == reg["payload"]["plan.json"] and
            all(reg[k] == parent[k] for k in ("base_files","base_archive_sha256")) and
            all(sha((HERE/k).read_bytes()) == reg["payload"][k] for k in ("guest.py","confirm_panel.py")) and
            reg["payload"]["controller"] == plan["protocol"]["controller_sha256"],"different registration")
    artifacts = {}
    if payload:
        require(sha(payload.read_bytes()) == reg["archive_sha256"],"different overlay")
        with tarfile.open(payload) as src:
            blobs={e.name:src.extractfile(e).read() for e in src}
        require({k:sha(v) for k,v in blobs.items()} == reg["payload"],"different payload contents")
        for solver,digest in plan["binaries"].items():
            binary=blobs["bin/"+solver]
            require(sha(binary)==digest,"different contestant")
            artifacts[solver]=dict(name="Main",mode="exec",data_b64=base64.b64encode(binary).decode())
    return plan,reg,artifacts


def selection(plan, source):
    require(sha(source.read_bytes()) == plan["protocol"]["selection_primary_sha256"],"different selection archive")
    with tarfile.open(source) as src:
        old=list(map(json.loads,src.extractfile("output/trials.jsonl")))
    for cell,route,status in ((["24223","radix",61],"accepted","Accepted"),(["24223","block8",13],"timed_out","Time Limit Exceeded")):
        group=[r for r in old if r["cell"][1:] == cell]
        require(len(group)==3 and all(r["route"]==route and r["requests"]["native"]["receipt"]["status"]==status for r in group)
                and cell in plan["protocol"]["cells"], "changed retrospective selection")


def check_receipt(plan, cell, arm, receipt, stdout, calls):
    size,_,ms=cell
    sample=dict(receipt=receipt,limit_ms=ms,stdout_sha256=sha(stdout.encode()))
    expected=plan["inputs"][size]["expected_stdout"]
    require(receipt["status"] in ("Accepted","Time Limit Exceeded") and stdout in ("",expected),"unexpected verdict or output")
    if arm=="native":
        require(calls==["native"],"control must execute one native target")
    elif calls==["measured"]:
        require(receipt["status"]=="Accepted","single measured call may only directly accept these correct programs")
        price=plan["models"][arm]
        frozen=dict(policy=price["policy"],model_binding=price["binding"],runtime_options_id=plan["runtime_options_id"])
        checks.check_judge(sample,frozen,{"installed_files":plan["runtime"]["files"]},sha(expected.encode()))
        return "direct"
    else:
        require(calls==["measured","native"],"confirmation requires separate measured and native target executions")
    checks.check_native(sample,sha(expected.encode()))
    require(receipt.get("score") is None,"native score changed")
    return "control" if arm=="native" else "confirmed"


def summarize(rows):
    totals={}
    cells=defaultdict(list)
    for row in rows:
        cells[tuple(row["cell"])].append(row)
    for arm in ("old","corrected"):
        direct,authority,agreement=Counter(),Counter(),Counter()
        times=[]
        for row in (r for r in rows if r["arm"]==arm):
            control=next(r for r in cells[tuple(row["cell"])] if r["rep"]==row["rep"] and r["arm"]=="native")
            label="agree" if row["status"]==control["status"] else ("false_ac" if row["status"]=="Accepted" else "false_tle")
            if row["route"]=="direct":
                direct[label]+=1
            authority[row["route"]]+=1
            agreement[label]+=1
            times.append(row["elapsed_ns"])
        totals[arm]=dict(routes=authority,public_comparison=agreement,direct_comparison=direct,
                         median_request_elapsed_ns=median(times))
    details=[]
    for cell,samples in cells.items():
        comparison={arm:[dict(verdict=r["status"],authority=r["route"],source=r["source"],stdout=r["stdout"])
                         for r in sorted(samples,key=lambda r:r["rep"]) if r["arm"]==arm]
                    for arm in ("native","old","corrected")}
        require(all(len(v)==3 for v in comparison.values()),"incomplete arm")
        details.append(dict(cell=list(cell),native_mixed=len({r["verdict"] for r in comparison["native"]})>1,arms=comparison))
    return dict(http_requests=len(rows),target_executions=sum(len(row["calls"]) for row in rows),
                totals=totals,cells=sorted(details,key=lambda c:c["cell"]))


def replay(payload=None):
    plan,reg,artifacts=registered(payload)
    selection(plan,make.MARGIN/"evidence/primary.tar.gz")
    hosts=read(HERE/"evidence/infrastructure.json")
    require(set(hosts)=={"primary","repeat"},"missing guest")
    past=[*read(make.LIVE/"evidence/infrastructure.json").values(),
          *read(HERE.parent/"gce-v13-paths-cutoffs/evidence/infrastructure.json").values()]
    past.extend(read(make.MARGIN/"evidence/infrastructure.json").values())
    all_hosts=[*hosts.values(),*past]
    for field in ("instance_id","boot_disk_id","boot_sha256"):
        require(len({host[field] for host in all_hosts})==len(all_hosts),"reused guest or disk")
    result={}
    for phase,host in hosts.items():
        archive=HERE/"evidence"/(phase+".tar.gz")
        platform,cleanup=host["platform"],host["cleanup"]
        require(host["exit"]==0 and host["raw_sha256"]==sha(archive.read_bytes()) and host["registration_commit"]==FREEZE and
                host["archive_sha256"]==reg["archive_sha256"] and host["base_archive_sha256"]==reg["base_archive_sha256"] and
                platform["cpu_platform"]=="AMD Milan" and platform["machine_type"]=="n2d-standard-4" and platform["threads_per_core"]==1 and
                not platform["external_ip"] and not platform["service_account"] and cleanup["instance_http"]==cleanup["boot_disk_http"]==404 and cleanup["key_removed"],
                "guest identity or cleanup")
        with tarfile.open(archive) as src:
            local=json.load(src.extractfile("output/platform.json"))
            rows=list(map(json.loads,src.extractfile("output/trials.jsonl")))
            windows=list(map(json.loads,src.extractfile("output/exec-trace.txt")))
        require(local["phase"]==phase and local["boot_sha256"]==host["boot_sha256"] and local["affinity"]==[1] and
                local["cpuset"]==local["siblings"]=="1" and local["controller_sha256"]==reg["payload"]["controller"] and
                local["plan_sha256"]==reg["payload"]["plan.json"],"guest identity or source mismatch")
        require(len(rows)==reg["expected_rows"]["."],"wrong number of public requests")
        observed,hashes=[],defaultdict(set)
        for i,(row,(idx,events),(rep,cell,arm)) in enumerate(zip(rows,windows,schedule(plan,phase),strict=True)):
            require(i==idx==row["index"] and [rep,cell,arm]==[row["rep"],row["cell"],row["arm"]] and
                    type(row["elapsed_ns"]) is int and row["elapsed_ns"]>0,"different request order or timing")
            if artifacts:
                body=ordinary(plan,cell,artifacts[cell[1]])
                require(not any(k.startswith("work_measurement") for k in body) and sha(json.dumps(body).encode())==row["request_sha256"],
                        "request differs from ordinary registered body")
            require(re.fullmatch("[0-9a-f]{64}",row["request_sha256"]) is not None,"request digest")
            hashes[tuple(cell)].add(row["request_sha256"])
            calls=attempts(events)
            response=row["result"]
            route=check_receipt(plan,cell,arm,response,row["stdout"],calls)
            observed.append(dict(cell=cell,rep=rep,arm=arm,route=route,status=response["status"],source=response["verdict_source"],
                                 stdout=row["stdout"],elapsed_ns=row["elapsed_ns"],calls=calls))
        require(all(len(h)==1 for h in hashes.values()),"ordinary requests differ between arms")
        result[phase]=summarize(observed)
    return result


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--payload",type=Path)
    p.add_argument("--verify",action="store_true")
    args=p.parse_args()
    result=replay(args.payload)
    if args.verify:
        require(json.loads(json.dumps(result))==read(HERE/"results.json"),"different results")
        print("Verified 72 single public graph calls and every native or measured target attempt.")
    else:
        print(json.dumps(result,indent=2))
