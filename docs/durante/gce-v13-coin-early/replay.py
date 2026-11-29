"""Reconcile two real judging policies on new minimum-coins inputs and an earlier boundary."""
import argparse
import base64
from collections import Counter
from fractions import Fraction
import importlib.util
import json
from pathlib import Path
import sys
import tarfile

import prepare
from prepare import read, sha

HERE = Path(__file__).resolve().parent
for study in ("gce-v13-edit-live","gce-v13-coin-live","gce-v13-edit-live-verdicts","gce-v13-edit-cutoff-cost","gce-v13-coin-discount"):
    sys.path.append(str(HERE.parent/study))
# The new guest installs the preceding frozen scheduler under this exact alias.
spec = importlib.util.spec_from_file_location("discount_schedule",prepare.DISCOUNT/"cutoff.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
sys.modules["discount_schedule"] = module
import cutoff
from coin_panel import request
from coin_results import arm_results
from paired_receipts import checked_rows, require

FREEZE = "19741165687c246c01e4730b4711f4772a392068"
REG = "1ce0f42a73bd69fa7fce5880f21b97f92776acb2a691bb8c26fbe22354bd0df9"


def registered(path):
    reg = read(HERE/"registration.json")
    require(sha((HERE/"registration.json").read_bytes())==REG,"different registration")
    plan=prepare.plan()
    require(plan==read(HERE/"plan.json") and sha((HERE/"plan.json").read_bytes())==reg["payload"]["plan.json"],"different frozen source")
    parent=read(prepare.DISCOUNT/"registration.json")
    require(reg["base_files"]==parent["base_files"] and reg["base_archive_sha256"]==parent["base_archive_sha256"] and
            reg["payload"]["cutoff.py"]==sha((HERE/"cutoff.py").read_bytes()) and
            reg["payload"]["discount_schedule.py"]==parent["payload"]["cutoff.py"]==sha((prepare.DISCOUNT/"cutoff.py").read_bytes()) and
            all(v==parent["payload"][k] for k,v in reg["payload"].items() if k not in ("cutoff.py","plan.json","discount_schedule.py")),
            "different runtime, solver or guest")
    artifacts = {}
    if path:
        require(sha(path.read_bytes())==reg["archive_sha256"],"different archive")
        with tarfile.open(path) as src:
            files={m.name:src.extractfile(m).read() for m in src}
        require({k:sha(v) for k,v in files.items()}==reg["payload"],"different registered member")
        for name, digest in plan["binaries"].items():
            raw=files["bin/"+name]
            require(sha(raw)==digest,"different ELF bytes")
            artifacts[name]=dict(name="Main",mode="exec",data_b64=base64.b64encode(raw).decode())
    return plan,reg,artifacts


def panel(rows, plan):
    arms = {}
    for arm in ("baseline","adaptive"):
        stats=arm_results(rows,arm)
        priced=Counter()
        for r in rows:
            _,size,_,limit=r["cell"]
            price=cutoff.price_for(plan,arm,size,limit)
            clock=r["requests"][arm]["receipt"]
            source=clock["work_measurement_execution"]["termination_source"]
            choice=r["routes"][arm]
            if price=="upper" and source in ("durante_work_clock","durante_work_clock_final"):
                require(choice=="fallback","upper crossing directly issued TLE")
            priced[price+"/"+source+"/"+choice]+=1
        stats["stops_by_price_and_route"]=priced
        arms[arm]=stats
    baseline, adaptive=arms["baseline"],arms["adaptive"]
    cost=Fraction(adaptive["total_cpu_ns"],baseline["total_cpu_ns"])
    count=lambda arm: arm["routes"]["accepted"]+arm["routes"]["timed_out"]
    retained=Fraction(count(adaptive),count(baseline)) if count(baseline) else None
    return dict(trials=len(rows),http_requests=sum(len(r["requests"]) for r in rows),adaptive_over_baseline_cpu=str(cost),
                direct_retained=str(retained) if retained is not None else None,**arms)


def replay(payload=None):
    plan, reg, artifacts=registered(payload)
    hosts=read(HERE/"evidence/infrastructure.json")
    earlier=[h for p in (prepare.SOURCE,prepare.DISCOUNT) for h in read(p/"evidence/infrastructure.json").values()]
    require(set(hosts)=={"primary","repeat"} and all(len({h[k] for h in [*hosts.values(),*earlier]})==6 for k in
                ("boot_sha256","boot_disk_id","instance_id")),"duplicate guests")
    result={}
    for phase,h in hosts.items():
        rows=checked_rows(phase,h,plan,reg,artifacts,evidence=HERE/"evidence",freeze=FREEZE,routing=cutoff,request=request,
                          fixture_stdout=lambda solver,expected:expected)
        focus=[r for r in rows if r["cell"][1]==plan["protocol"]["target"]]
        grid=[r for r in rows if r["cell"][1]!=plan["protocol"]["target"]]
        require(len(grid)==96 and len(focus)==7 and all(r["cell"][2:]==["accumulator",17] for r in focus),"incomplete panels")
        g,f=panel(grid,plan),panel(focus,plan)
        a=g["adaptive"]
        passes=(Fraction(g["adaptive_over_baseline_cpu"])<=Fraction(9,10) and g["direct_retained"] is not None and
                Fraction(g["direct_retained"])>=Fraction(9,10) and a["direct_wrong"]==a["direct_on_mixed_cells"]==0 and
                a["routes"]["accepted"]>0 and a["stops_by_price_and_route"]["lower/durante_work_clock/timed_out"]>0)
        by_factor={}
        for idx,factor in enumerate(plan["protocol"]["factors"]):
            by_factor[factor]=panel([r for r in grid if r["cell"][3]==plan["inputs"][r["cell"][1]]["grid_ms"][idx]],plan)
        by_solver={s:panel([r for r in grid if r["cell"][2]==s],plan) for s in plan["protocol"]["solvers"]}
        result[phase]=dict(grid=g,focus=f,by_factor=by_factor,by_solver=by_solver,grid_qualifies=passes,
                           focus_direct_error_free=all(f[k]["direct_wrong"]==0 for k in ("baseline","adaptive")))
    return result


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--verify",action="store_true")
    cli.add_argument("--payload",type=Path)
    opts=cli.parse_args(); result=replay(opts.payload)
    if opts.verify:
        require(json.loads(json.dumps(result))==read(HERE/"results.json"),"different empirical results")
        print("Verified 206 paired coin trials, two work clocks, ordinary native controls and every conditional native fallback.")
    else:
        print(json.dumps(result,indent=2))
