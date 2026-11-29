"""Verify ordinary responses and compare the preregistered models to independent native controls."""
import argparse
import base64
import json
from pathlib import Path
import subprocess
import sys

from prepare import BASE, HERE, encode, plan, read_archive, sha
from observe_panel import request
from replay_observe import PUBLIC_MODELS, registered_boots, require, summarize

FREEZE = "79858854b81ddba2b5fcf1b963e654017fdd5c5b"
REGISTRATION = "108a6bc839c4885598f5f2cbd49c72e28cdadd4d71a746a0a584e0352e62a7cf"
MODELS = (*PUBLIC_MODELS, "binary_hot", "binary_work_hot")


def registration(payload=None):
    p, parent = plan()
    raw = (HERE/"registration.json").read_bytes()
    require(sha(raw) == REGISTRATION, "changed public registration")
    reg = json.loads(raw)
    files = dict(parent["payload"])
    files["plan.json"] = sha(encode(p))
    require(files == reg["payload"] and all(reg[k] == parent[k] for k in ("base_archive_sha256", "base_files")),
            "unregistered guest, plan, or runtime")
    require(reg["expected_rows"] == {".":108}, "unexpected registered sample count")
    if payload:
        blobs = read_archive(payload, reg)
        for cell in p["protocol"]["cells"]:
            artifact = dict(name="Main", mode="exec", data_b64=base64.b64encode(blobs["bin/"+cell[1]]).decode())
            expected = reg["request_sha256"][json.dumps(cell, separators=(",", ":"))]
            require(sha(json.dumps(request(p, cell, artifact)).encode()) == expected, "public request hash")
    return p, reg


def loop_forecasts(p, name, solver, sample):
    site = p["site_models"][solver]
    h = p["cases"][name]["visits"][solver]
    work = p["fitted"]["cycles"] * (sample["cycles_x16"] / 16) + p["fitted"]["bytes"] * sample["bytes"]
    hot_offset, hot_price = site["binary_hot"]
    offset, work_price, loop_price = site["binary_work_hot"]
    return dict(binary_hot=hot_offset + hot_price*h, binary_work_hot=offset + (work_price*work + loop_price*h))


def compare_standalone(result, path):
    raw = path.read_bytes()
    protocol = json.loads((HERE/"protocol.json").read_bytes())
    require(sha(raw) == protocol["durante_results_sha256"], "unregistered standalone results")
    prior = json.loads(raw)
    comparisons = {}
    for phase, boot in result["boots"].items():
        previous = {(c["case"], c["solver"]): c for c in prior[phase]["cells"]}
        rows = []
        for cell in boot["cells"]:
            name, solver = cell["case"], cell["solver"]
            source = previous.pop((name, solver))
            if not cell["complete"]:
                continue
            rows.append(dict(case=name, solver=solver,
                             native_ratio=cell["independent_median_ns"]/source["median_native_ns"],
                             work_hot_forecast_ratio=cell["forecast_ns"]["binary_work_hot"]/source["forecast_ns"]["binary_work_hot"],
                             public_work_hot_error=cell["signed_relative_error"]["binary_work_hot"],
                             standalone_work_hot_error=source["signed_relative_error"]["binary_work_hot"]))
        require(not previous, "different public/standalone cell set")
        comparisons[phase] = rows
    return comparisons


def replay(payload=None):
    p, reg = registration(payload)
    evidence = HERE/"evidence"
    hosts = json.loads((evidence/"infrastructure.json").read_bytes())
    parent_hosts = json.loads((BASE/"evidence/infrastructure.json").read_bytes())
    for host in hosts.values():
        for key in ("instance_id", "boot_disk_id", "boot_sha256"):
            require(all(host[key] != prev[key] for prev in parent_hosts.values()), "reused public reference guest")
        copies = host["independent_downloads"]
        require(all(copies[k] == host["raw_sha256"] for k in ("first_sha256", "second_sha256", "remote_sha256")),
                "independent raw captures differ")
        cleanup = host["independent_cleanup"]
        require(cleanup["instances"] == cleanup["disks"] == 404 and cleanup["key_absent"] is True, "independent cleanup")
    result = {}
    for phase, paired, rows in registered_boots(p, reg, evidence, FREEZE):
        for row in rows:
            if row["arm"] != "observe":
                continue
            name, solver = row["cell"]
            sample = paired[name,solver,row["rep"],"observe"]
            if "forecast_ns" not in sample:
                continue
            receipt = subprocess.check_output([sys.executable, "-B", BASE/"replay_observe.py", "--estimate-response", "-"],
                                              input=json.dumps(row["result"]).encode())
            expected = dict(authority="diagnostic_only", model_reference=p["durante_freeze"], forecast_ns=sample["forecast_ns"])
            require(json.loads(receipt) == expected, "operator CLI disagrees with the recorded prices")
            sample["forecast_ns"].update(loop_forecasts(p, name, solver, sample))
        result[phase] = summarize(p, paired, MODELS)
    return dict(boots=result, requests=216, all_cells_complete=all(b["complete_cells"]==18 for b in result.values()))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--payload", type=Path)
    output = cli.add_mutually_exclusive_group()
    output.add_argument("--verify", action="store_true")
    output.add_argument("--standalone-results", type=Path, metavar="RESULTS")
    args = cli.parse_args()
    result = replay(args.payload)
    if args.verify:
        require(result == json.loads((HERE/"results.json").read_bytes()), "published scoring differs")
        print("Verified 216 ordinary requests; complete cells:", {k:v["complete_cells"] for k,v in result["boots"].items()})
    elif args.standalone_results:
        sys.stdout.buffer.write(encode(compare_standalone(result, args.standalone_results)))
    else:
        sys.stdout.buffer.write(encode(result))
