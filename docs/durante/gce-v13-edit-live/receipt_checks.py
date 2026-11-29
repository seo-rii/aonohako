"""Verify the real work-clock and native HTTP receipts of a registered CPU1 guest."""
from collections import Counter, defaultdict
from fractions import Fraction
import json
from pathlib import Path
import re
import runpy
from statistics import median
import sys
import tarfile

from panel import AC, TLE, request, schedule, sha

HERE = Path(__file__).resolve().parent
TRANSFER = HERE.parent / "gce-v13-judge-transfer"
sys.path.insert(0, str(TRANSFER))
transfer = runpy.run_path(str(TRANSFER / "verify.py"))
checks = transfer["V13"]
require = checks.require


def read(path):
    return json.loads(path.read_bytes())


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


def verified_trials(phase, item, plan, reg, artifacts, *, evidence, registration_commit, route, statuses, request_builder=request):
    platform = item["platform"]
    cleanup = item["cleanup"]
    archive = evidence/(phase+".tar.gz")
    require(item["registration_commit"] == registration_commit and item["archive_sha256"] == reg["archive_sha256"] and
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
                wire = json.dumps(request_builder(plan,cell,artifacts[solver],kind)).encode()
                require(sha(wire) == record["request_sha256"], "request differs from registered payload")
            require(re.fullmatch("[0-9a-f]{64}",record["request_sha256"]) is not None, "request identity missing")
            oracle=sha(plan["inputs"][size]["expected_stdout"].encode())
            sample=dict(receipt=record["receipt"],limit_ms=limit,stdout_sha256=sha(record["stdout"].encode()))
            require(sample["receipt"]["status"] in statuses, "unverified result")
            if kind == "clock":
                checks.check_judge(sample,clock,{"installed_files":plan["runtime"]["files"]},oracle)
                transfer["check_measured_cpu"](sample["receipt"])
            else:
                checks.check_native(sample,oracle)
        require(len(processes) == len(set(processes)), "native comparison or fallback reused another run")
        if choice == "fallback":
            require(group["native"]["request_sha256"] == group["fallback"]["request_sha256"], "independent native bodies differ")
    require(next(events,None) is None, "unexpected trace window")
    steal = int(host["after"].split()[8])-int(host["before"].split()[8])
    require(steal >= 0, "negative CPU steal ticks")
    return rows, steal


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
