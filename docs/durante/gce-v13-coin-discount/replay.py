"""Replay two lower clock prices, their actual native fallbacks, and the original near-limit error."""
import argparse
import base64
from collections import Counter, defaultdict
from fractions import Fraction
import json
from pathlib import Path
import subprocess
import sys
import tarfile

import prepare
from prepare import read, sha

HERE = Path(__file__).resolve().parent
LIVE = HERE.parent/"gce-v13-edit-live"
for directory in (prepare.SOURCE, LIVE, HERE.parent/"gce-v13-edit-live-verdicts", prepare.PAIRED):
    sys.path.append(str(directory))
import cutoff
from coin_panel import request
from paired_receipts import checked_rows
from receipt_checks import require

FREEZE = "9e103c4b4aa3a2a313b3f2bb7e47166e5eb129b7"
REGISTRATION = "7abff4339c1dbd171f1eaf98cb7921cc77a00aff7ddca2df70424358a5d79a42"


def package(path):
    require(sha((HERE/"registration.json").read_bytes()) == REGISTRATION, "changed registration")
    reg = read(HERE/"registration.json")
    plan = prepare.plan()
    require(plan == read(HERE/"plan.json") and sha((HERE/"plan.json").read_bytes()) == reg["payload"]["plan.json"],
            "changed frozen model or schedule")
    parent = read(prepare.SOURCE/"registration.json")
    guest = (prepare.PAIRED/"guest.py").read_bytes().replace(b"from panel import environment, request, sha",
                                                           b"from coin_panel import environment, request, sha")
    require(sha((prepare.SOURCE/"coin_panel.py").read_bytes()) == reg["payload"]["coin_panel.py"] and
            sha((LIVE/"panel.py").read_bytes()) == reg["payload"]["panel.py"], "different public request implementation")
    require(sha(guest) == reg["payload"]["guest.py"] and sha((HERE/"cutoff.py").read_bytes()) == reg["payload"]["cutoff.py"],
            "different collector or decision rule")
    for name in ("coin_panel.py","panel.py",*("bin/"+s for s in plan["binaries"])):
        require(reg["payload"][name] == parent["payload"][name], "different binary or request contract")
    artifacts = {}
    if path:
        require(sha(path.read_bytes()) == reg["archive_sha256"], "changed overlay")
        with tarfile.open(path) as f:
            blobs = {m.name:f.extractfile(m).read() for m in f}
        require({k:sha(b) for k,b in blobs.items()} == reg["payload"], "unexpected overlay member")
        for solver,digest in plan["binaries"].items():
            blob = blobs["bin/"+solver]
            require(sha(blob) == digest, "wrong executable")
            artifacts[solver] = dict(name="Main",mode="exec",data_b64=base64.b64encode(blob).decode())
    return plan,reg,artifacts


def arm_results(rows, arm):
    routes, stops, native_counts = Counter(), Counter(), Counter()
    cpu = fallback_cpu = native_cpu = direct_wrong = fallback_wrong = 0
    cells = defaultdict(list)
    disagreements = []
    for row in rows:
        calls = row["requests"]
        native, meter = (calls[k]["receipt"] for k in ("native",arm))
        for record in calls.values():
            response = record["receipt"]
            require(response.get("cpu_time_sampling") is None and response.get("cpu_time_normalization") is None and
                    response["status"] in ("Accepted","Time Limit Exceeded"), "different native accounting or outcome")
        route = row["routes"][arm]
        routes[route] += 1
        stops[meter["work_measurement_execution"]["termination_source"]] += 1
        native_counts[native["status"]] += 1
        cpu += meter["cpu_time_ns"]
        native_cpu += native["cpu_time_ns"]
        final = meter
        if route == "fallback":
            final = calls[arm+"_fallback"]["receipt"]
            fallback_cpu += final["cpu_time_ns"]
        if final["status"] != native["status"]:
            direct_wrong += route != "fallback"
            fallback_wrong += route == "fallback"
            disagreements.append(dict(cell=row["cell"],route=route,native=native["status"],native_ns=native["cpu_time_ns"],
                                      final=final["status"],final_ns=final["cpu_time_ns"]))
        cells[tuple(row["cell"][1:])].append((route,native["status"]))
    mixed = [g for g in cells.values() if len({n for _,n in g})>1]
    return dict(routes=routes,stops=stops,native=native_counts,direct_wrong=direct_wrong,
                fallback_disagreements=fallback_wrong,disagreements=disagreements,
                mixed_native_cells=len(mixed),direct_on_mixed_cells=sum(any(r!="fallback" for r,_ in g) for g in mixed),
                clock_cpu_ns=cpu,fallback_cpu_ns=fallback_cpu,total_cpu_ns=cpu+fallback_cpu,
                native_comparison_cpu_ns=native_cpu,over_native=str(Fraction(cpu+fallback_cpu,native_cpu)))


def panel(rows):
    original,candidate = (arm_results(rows, arm) for arm in ("baseline","adaptive"))
    historical_direct = len(rows)-original["routes"]["fallback"]
    candidate_direct = len(rows)-candidate["routes"]["fallback"]
    return dict(trials=len(rows),http_requests=sum(len(r["requests"]) for r in rows),historical=original,corrected=candidate,
                direct_change=candidate_direct-historical_direct,
                retained=str(Fraction(candidate_direct,historical_direct)) if historical_direct else None,
                corrected_over_historical_cpu=str(Fraction(candidate["total_cpu_ns"],original["total_cpu_ns"])))


def replay(payload):
    # This verifies the original 33 historical calibration completions and the
    # registration of their minimum before it is used in the updated interval.
    subprocess.run([sys.executable,"-B","replay.py","--verify"],cwd=prepare.SOURCE,stdout=subprocess.DEVNULL,check=True)
    plan,reg,artifacts=package(payload)
    hosts=read(HERE/"evidence/infrastructure.json")
    earlier=read(prepare.SOURCE/"evidence/infrastructure.json")
    require(set(hosts)=={"primary","repeat"} and all(len({v[k] for v in [*hosts.values(),*earlier.values()]})==4
            for k in ("boot_sha256","instance_id","boot_disk_id")), "missing fresh guest")
    result={}
    for phase,host in hosts.items():
        rows=checked_rows(phase,host,plan,reg,artifacts,evidence=HERE/"evidence",freeze=FREEZE,routing=cutoff,
                          request=request,fixture_stdout=lambda solver,oracle:oracle)
        grid=[]; targeted=defaultdict(list)
        for row in rows:
            _,size,solver,limit=row["cell"]
            if limit in plan["inputs"][size]["grid_ms"]:
                grid.append(row)
            else:
                require(size==plan["protocol"]["target"] and solver==plan["protocol"]["target_solver"], "different target")
                targeted[limit].append(row)
        require(len(grid)==96 and set(targeted)=={16,17,18} and all(len(v)==7 for v in targeted.values()),
                "incomplete panels")
        by_limit={str(k):panel(v) for k,v in sorted(targeted.items())}
        g=panel(grid)
        c=g["corrected"]
        focus=by_limit["17"]["corrected"]
        passes=(not focus["direct_wrong"] and not focus["direct_on_mixed_cells"] and not c["direct_wrong"]
                and not c["direct_on_mixed_cells"] and c["routes"]["accepted"]>0 and c["stops"]["durante_work_clock"]>0)
        result[phase]=dict(grid=g,targeted_ms=by_limit,all=panel(rows),qualifies=passes)
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify",action="store_true")
    parser.add_argument("--payload",type=Path)
    args=parser.parse_args(); result=replay(args.payload)
    if args.verify:
        require(json.loads(json.dumps(result))==read(HERE/"results.json"), "different results")
        print("Verified 234 paired historical/corrected live trials and their independent native fallbacks.")
    else:
        print(json.dumps(result,indent=2))
