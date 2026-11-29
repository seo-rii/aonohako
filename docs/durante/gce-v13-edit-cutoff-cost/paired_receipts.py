"""Reconcile scheduled public requests for two live clocks and conditional native fallbacks."""
import json
import re
import tarfile

from panel import sha
from receipt_checks import checks, require, trace_pid, transfer
from verdict import AC, TLE, WA

ARMS = ("baseline", "adaptive")


def checked_rows(phase, info, plan, reg, artifacts, *, evidence, freeze, routing, request, fixture_stdout, immediate_fallback=False):
    path = evidence/(phase+".tar.gz")
    cleanup = info["cleanup"]
    host = info["platform"]
    require(info["exit"] == 0 and info["registration_commit"] == freeze and
            info["base_archive_sha256"] == reg["base_archive_sha256"] and info["archive_sha256"] == reg["archive_sha256"] and
            info["raw_sha256"] == sha(path.read_bytes()) and cleanup["instance_http"] == cleanup["boot_disk_http"] == 404 and
            cleanup["key_removed"] and host["machine_type"] == "n2d-standard-4" and host["cpu_platform"] == "AMD Milan" and
            host["threads_per_core"] == 1 and not host["external_ip"] and not host["service_account"], "guest identity or cleanup")
    with tarfile.open(path) as arc:
        cpu = json.load(arc.extractfile("output/platform.json"))
        rows = list(map(json.loads, arc.extractfile("output/trials.jsonl")))
        windows = iter(map(json.loads, arc.extractfile("output/exec-trace.txt").read().splitlines()))
    require(cpu["phase"] == phase and cpu["boot_sha256"] == info["boot_sha256"] and
            cpu["plan_sha256"] == reg["payload"]["plan.json"] and cpu["cpus"] == [1] and
            cpu["siblings"] == cpu["cpuset"] == "1" and len(rows) == reg["expected_rows"]["."], "CPU placement or lost row")
    for index, (row, (cell, order)) in enumerate(zip(rows, routing.orders(plan, phase), strict=True)):
        require(row["index"] == index and row["cell"] == cell and set(row["routes"]) == set(ARMS), "changed trial")
        _, size, solver, limit = cell
        records = row["requests"]
        processes = set()
        oracle = plan["inputs"][size]["expected_stdout"]
        actual = fixture_stdout(solver, oracle)
        for position, label in enumerate(order):
            measured = label in ARMS
            record = records[label]
            receipt = record["receipt"]
            window_idx, arm, lines = next(windows)
            require(window_idx == index and arm == label, "misattributed CPU trace")
            pid = trace_pid(lines, measured)
            require(pid not in processes, "reused control, fallback or clock execution")
            processes.add(pid)
            if artifacts:
                wire = request(plan, cell, artifacts[solver], "clock" if measured else "native")
                require(sha(json.dumps(wire).encode()) == record["request_sha256"], "serialized request changed")
            require(re.fullmatch("[0-9a-f]{64}", record["request_sha256"]) and receipt["status"] in (AC, WA, TLE), "unverified response")
            if receipt["status"] != TLE:
                require(record["stdout"] == actual, "incorrect registered fixture output")
            sample = dict(receipt=receipt, limit_ms=limit, stdout_sha256=sha(record["stdout"].encode()))
            if measured:
                price = routing.price_for(plan, label, size, limit)
                prefix = "upper_" if price == "upper" else ""
                clock = dict(policy=plan[prefix+"policy"], model_binding=plan[prefix+"binding"], runtime_options_id=plan["runtime_options_id"])
                checks.check_judge(sample, clock, {"installed_files":plan["runtime"]["files"]}, sha(oracle.encode()))
                transfer["check_measured_cpu"](receipt)
                choice = routing.decision(receipt, price, plan["upper"], limit)
                require(choice == row["routes"][label], "changed route")
                if choice == "fallback":
                    if immediate_fallback:
                        order.insert(position + 1, label+"_fallback")
                    else:
                        order.append(label+"_fallback")
            else:
                checks.check_native(sample, sha(oracle.encode()))
                require(record["request_sha256"] == records["native"]["request_sha256"], "different native request")
        require(order == list(records) and records["baseline"]["request_sha256"] == records["adaptive"]["request_sha256"], "changed comparisons")
    require(next(windows, None) is None, "unexpected requests in trace")
    return rows
