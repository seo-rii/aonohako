"""Replay the live clock, the actual fallback requests and their independent native comparisons."""
import argparse
import base64
from collections import Counter, defaultdict
from fractions import Fraction
import json
from pathlib import Path
import re
import runpy
from statistics import median
import sys
import tarfile

import prepare
from panel import AC, TLE, request, route, schedule, sha

HERE = Path(__file__).resolve().parent
TRANSFER = HERE.parent / "gce-v13-judge-transfer"
sys.path.insert(0, str(TRANSFER))
transfer = runpy.run_path(str(TRANSFER / "verify.py"))
checks = transfer["V13"]
require = checks.require
FROZEN = "b130979a5a598dca08a6d90755ba22079624fb78"
REGISTRATION = "a4dccfdab2eb22f00ef2fa7f3f7b3f7066235647f6b6d5b7e2fa270a0be6020d"


def read(path):
    return json.loads(path.read_bytes())


def registered(payload):
    plan, reg = read(HERE/"plan.json"), read(HERE/"registration.json")
    require(sha((HERE/"registration.json").read_bytes()) == REGISTRATION and
            sha((HERE/"plan.json").read_bytes()) == reg["payload"]["plan.json"] and
            plan["protocol"] == read(HERE/"protocol.json"), "changed registration")
    for key, value in prepare.calibrated().items():
        require(plan[key] == value, "different historical price, scale or binding")
    historical = read(prepare.OLD/"plan.json")
    require(plan["runtime"] == historical["runtime"] and plan["controller"] == historical["controller"] and
            plan["width_archive"] == prepare.WIDTH and
            sha((HERE/"bit-vector.cpp").read_bytes()) == plan["bit_vector_source_sha256"], "different inputs or runtime")
    for script in ("guest.py", "panel.py"):
        require(sha((HERE/script).read_bytes()) == reg["payload"][script], "different guest source")
    for n,m,s1,s2,alphabet in plan["protocol"]["new_inputs"]:
        a,b = prepare.tools["text"](n,s1,alphabet),prepare.tools["text"](m,s2,alphabet)
        ns = Fraction(plan["baseline_per_cell"]) * n * m
        limits = [-(-Fraction(f)*ns // 1_000_000) for f in plan["protocol"]["factors"]]
        require(plan["inputs"][str(n)] == dict(stdin=f"{a}\n{b}\n",
                expected_stdout=f"{prepare.tools['bit_distance'](a,b)}\n", limits_ms=limits), "input, answer or limits")
    artifacts = {}
    if payload:
        require(sha(payload.read_bytes()) == reg["archive_sha256"], "different supplied archive")
        with tarfile.open(payload) as tar:
            for name, digest in plan["binaries"].items():
                data = tar.extractfile("bin/"+name).read()
                require(sha(data) == digest == reg["payload"]["bin/"+name], "different ELF")
                artifacts[name] = dict(name="Main",mode="exec",data_b64=base64.b64encode(data).decode())
    return plan, reg, artifacts


def trace_pid(lines, measured):
    targets = []
    for line in lines:
        hit = checks.TRACE.search(line)
        require(hit is not None, "malformed execution trace")
        cpu, path, pid = hit.groups()
        if Path(path).name in {"server","Main","drrun","libdynamorio.so"}:
            require(int(cpu) == 1, "trial left the registered CPU")
            targets.append((path,int(pid)))
    expected = ["server","drrun","libdynamorio.so"] if measured else ["server","Main"]
    require([Path(p).name for p,_ in targets] == expected and len({pid for _,pid in targets}) == 1 and
            targets[0][0] == "/opt/durante/server", "wrong clock or native trace")
    if measured:
        require(targets[1][0] == "/opt/durante/dynamorio/bin64/drrun", "unexpected measured launcher")
    return targets[0][1]


def summarize(trials):
    routes, clock_outcomes, meter_outcomes, hybrid_outcomes, causes, cells = [Counter() for _ in range(6)]
    by_cell = defaultdict(list)
    costs = []
    total_hybrid = total_control = 0
    for row in trials:
        rep,size,solver,limit = row["cell"]
        group = row["requests"]
        control = group["native"]["receipt"]
        clock = group["clock"]["receipt"]
        choice = row["route"]
        fallback = group.get("fallback")
        hybrid = fallback["receipt"] if fallback else clock
        def outcome(actual):
            status = actual["status"]
            return ("correct_" if status == control["status"] else "false_") + ("ac" if status == AC else "tle")
        routes[choice] += 1
        clock_outcomes[outcome(clock)] += 1
        hybrid_outcomes[outcome(hybrid)] += 1
        if not fallback:
            meter_outcomes[outcome(clock)] += 1
        causes[clock["work_measurement_execution"]["termination_source"]] += 1
        used_cpu = clock["cpu_time_ns"] + (fallback["receipt"]["cpu_time_ns"] if fallback else 0)
        costs.append(Fraction(used_cpu,control["cpu_time_ns"]))
        total_control += control["cpu_time_ns"]
        total_hybrid += used_cpu
        by_cell[size,solver,limit].append((control["status"], choice, hybrid["status"], rep))
    details = []
    for (size,solver,limit), group in by_cell.items():
        require(sorted(row[3] for row in group) == [0,1,2], "incomplete triplicate")
        native, choices, hybrid, _ = map(set,zip(*group))
        if len(choices) != 1:
            cells["mixed_route"] += 1
        if len(native) != 1:
            cells["mixed_native"] += 1
        if len(hybrid) != 1:
            cells["mixed_hybrid"] += 1
        if len(native) != 1 and choices != {"fallback"}:
            cells["issued_on_mixed_native"] += 1
        if choices == {"fallback"}:
            cells["all_fallback"] += 1
        if len(native) == 1 and choices in ({"accepted"}, {"timed_out"}):
            status = AC if choices == {"accepted"} else TLE
            cells[("correct_" if native == {status} else "false_")+("ac" if status == AC else "tle")] += 1
        details.append(dict(size=size, solver=solver, limit_ms=limit, samples=sorted(group,key=lambda r:r[3])))
    qualifies = (cells["correct_ac"] > 0 and cells["correct_tle"] > 0 and
                 not any(cells[k] for k in ("mixed_route","issued_on_mixed_native")) and
                 not any(meter_outcomes[k] for k in ("false_ac","false_tle")))
    return dict(trials=len(trials), http_requests=2*len(trials)+routes["fallback"], routes=routes,
                clock_outcomes=clock_outcomes, meter_outcomes=meter_outcomes, hybrid_outcomes=hybrid_outcomes,
                clock_terminations=causes, cells=cells, meter_criterion=qualifies,
                median_hybrid_over_native_cpu=str(median(costs)), total_hybrid_over_native_cpu=str(Fraction(total_hybrid,total_control)),
                total_hybrid_cpu_ns=total_hybrid, total_control_cpu_ns=total_control, groups=details)


def check_boot(phase, item, plan, reg, artifacts):
    platform = item["platform"]
    cleanup = item["cleanup"]
    archive = HERE/"evidence"/(phase+".tar.gz")
    require(item["registration_commit"] == FROZEN and item["archive_sha256"] == reg["archive_sha256"] and
            item["base_archive_sha256"] == reg["base_archive_sha256"] and sha(archive.read_bytes()) == item["raw_sha256"] and
            item["exit"] == 0 and cleanup["instance_http"] == cleanup["boot_disk_http"] == 404 and cleanup["key_removed"] and
            platform["machine_type"] == "n2d-standard-4" and platform["cpu_platform"] == "AMD Milan" and
            platform["threads_per_core"] == 1 and not platform["external_ip"] and not platform["service_account"], "guest identity or cleanup")
    clock = dict(policy=plan["policy"], model_binding=plan["binding"],runtime_options_id=read(HERE.parent/
        "gce-v13-judge-transfer/evidence/primary/v13/counter-probe.json")["rows"][0]["receipt"]["work_measurement_execution"]["time_estimate"]["runtime_options_id"])
    with tarfile.open(archive) as tar:
        host = json.load(tar.extractfile("output/platform.json"))
        rows = list(map(json.loads,tar.extractfile("output/trials.jsonl")))
        windows = list(map(json.loads,tar.extractfile("output/exec-trace.txt")))
    require(host["phase"] == phase and host["boot_sha256"] == item["boot_sha256"] and host["cpus"] == [1] and
            host["siblings"] == host["cpuset"] == "1" and host["plan_sha256"] == reg["payload"]["plan.json"], "CPU or guest trace")
    require(len(rows) == reg["expected_rows"]["."], "incomplete journal")
    events = iter(windows)
    for index,(row,(cell,order)) in enumerate(zip(rows,schedule(plan,phase),strict=True)):
        require(row["index"] == index and row["cell"] == cell, "changed schedule")
        _, size, solver, limit = cell
        group = row["requests"]
        choice = route(group["clock"]["receipt"],plan["upper"],limit)
        if choice == "fallback":
            order.append("fallback")
        require(choice == row["route"] and list(group) == order, "wrong fallback or request order")
        processes = []
        for kind in order:
            record = group[kind]
            idx, arm, lines = next(events)
            require(idx == index and arm == kind, "misattributed trace")
            processes.append(trace_pid(lines,kind == "clock"))
            if artifacts:
                wire = json.dumps(request(plan,cell,artifacts[solver],kind)).encode()
                require(sha(wire) == record["request_sha256"], "request differs from registered payload")
            require(re.fullmatch("[0-9a-f]{64}",record["request_sha256"]) is not None, "request identity missing")
            oracle=sha(plan["inputs"][size]["expected_stdout"].encode())
            sample=dict(receipt=record["receipt"],limit_ms=limit,stdout_sha256=sha(record["stdout"].encode()))
            require(sample["receipt"]["status"] in (AC,TLE), "unverified result")
            if kind == "clock":
                checks.check_judge(sample,clock,{"installed_files":plan["runtime"]["files"]},oracle)
                transfer["check_measured_cpu"](sample["receipt"])
            else:
                checks.check_native(sample,oracle)
        require(len(processes) == len(set(processes)), "native comparison or fallback reused another run")
        if choice == "fallback":
            require(group["native"]["request_sha256"] == group["fallback"]["request_sha256"], "independent native bodies differ")
    require(next(events,None) is None, "unexpected trace window")
    result = summarize(rows)
    result["steal_ticks"] = int(host["after"].split()[8])-int(host["before"].split()[8])
    return result


def replay(payload=None):
    plan, reg, artifacts = registered(payload)
    cloud = read(HERE/"evidence/infrastructure.json")
    require(set(cloud) == {"primary","repeat"} and all(cloud["primary"][key] != cloud["repeat"][key] for key in
            ("boot_sha256","instance_id","boot_disk_id")), "independent guests required")
    return {phase:check_boot(phase,item,plan,reg,artifacts) for phase,item in cloud.items()}


if __name__ == "__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--payload",type=Path)
    ap.add_argument("--verify",action="store_true")
    args=ap.parse_args()
    result=replay(args.payload)
    if args.verify:
        require(json.loads(json.dumps(result)) == read(HERE/"results.json"), "published results differ")
        print("Verified 336 live-clock decisions and their independent controls and actual fallbacks.")
    else:
        print(json.dumps(result,indent=2))
