"""Score the registered alternating pairs from their original Go benchmark output."""
import argparse
import hashlib
import json
from pathlib import Path
import re
from statistics import median
import tarfile


HERE = Path(__file__).resolve().parent
ROW = re.compile(r"BenchmarkInstallationV13/(\w+)\s+(\d+)\s+([\d.]+) ns/op\s+(\d+) B/op\s+(\d+) allocs/op")


def score(plan, trials):
    cells = {cell: {"base": [], "candidate": []} for cell in plan["cells"]}
    order = [(pair, arm) for pair in range(plan["rounds"])
             for arm in (("base", "candidate") if pair % 2 == 0 else ("candidate", "base"))]
    if [(t["round"], t["arm"]) for t in trials] != order:
        raise ValueError("missing or reordered trials")
    for trial in trials:
        lines = trial["stdout"].splitlines()
        if lines[-1:] != ["PASS"] or not {"goos: linux", "goarch: amd64", "pkg: aonohako/internal/durante"} <= set(lines):
            raise ValueError("wrong Go binary or incomplete benchmark")
        seen = []
        for line in lines:
            if not line.startswith("Benchmark"):
                continue
            match = ROW.fullmatch(line.strip())
            if not match or int(match[2]) != plan["iterations"]:
                raise ValueError("unexpected benchmark row: " + line)
            cell = match[1]
            seen.append(cell)
            metrics = (float(match[3]), int(match[4]), int(match[5]))
            if any(value <= 0 for value in metrics):
                raise ValueError("invalid benchmark metric")
            cells[cell][trial["arm"]].append(metrics)
        if seen != plan["cells"]:
            raise ValueError("incomplete benchmark cells")
    report = {}
    for cell, arms in cells.items():
        result = {}
        for i, metric in enumerate(("ns", "bytes", "allocations")):
            base = [item[i] for item in arms["base"]]
            candidate = [item[i] for item in arms["candidate"]]
            ratios = [c / b for b, c in zip(base, candidate, strict=True)]
            result[metric] = {"base_median": median(base), "candidate_median": median(candidate),
                              "paired_ratio_median": median(ratios), "pairs_lower": sum(r < 1 for r in ratios)}
        report[cell] = result
    limits = plan["adoption"]
    snapshot = report["snapshot"]
    criteria = {
        "snapshot_time": snapshot["ns"]["paired_ratio_median"] <= limits["snapshot_median_ns_ratio_max"],
        "snapshot_pairs": snapshot["ns"]["pairs_lower"] >= limits["snapshot_pairs_faster_min"],
        "snapshot_bytes": snapshot["bytes"]["paired_ratio_median"] <= limits["snapshot_median_bytes_ratio_max"],
        "every_read_fewer_allocations": all(report[cell]["allocations"]["pairs_lower"] == plan["rounds"]
                                             for cell in ("manifest", "launcher", "client")),
    }
    return {"rounds": plan["rounds"], "iterations_per_cell": plan["iterations"], "cells": report, "criteria": criteria}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    plan = json.loads((HERE / "protocol.json").read_bytes())
    reg = json.loads((HERE / "registration.json").read_bytes())
    cloud = json.loads((HERE / "evidence/gce.json").read_bytes())
    archive = HERE / "evidence/raw.tar.gz"
    if (hashlib.sha256(archive.read_bytes()).hexdigest() != cloud["raw"]["remote_sha256"] or
            cloud["raw"]["local_sha256"] != cloud["raw"]["remote_sha256"] or
            cloud["input"]["remote_archive_sha256"] != reg["archive_sha256"] or
            cloud["platform"]["cpu_platform"] != "AMD Milan" or cloud["platform"]["threads_per_core"] != 1 or
            cloud["cleanup"]["instance_http"] != 404 or cloud["cleanup"]["boot_disk_http"] != 404 or
            not cloud["cleanup"]["key_removed"] or cloud["guest"]["returncode"] != 0):
        raise ValueError("wrong measurement or cleanup receipts")
    with tarfile.open(archive) as tar:
        platform = json.load(tar.extractfile("output/platform.json"))
        trials = [json.loads(line) for line in tar.extractfile("output/trials.jsonl")]
    if (platform["affinity"] != [plan["cpu"]] or platform["siblings"] != str(plan["cpu"]) or
            cloud["input"]["boot_sha256"] != platform["boot_sha256"] or cloud["raw"]["boot_sha256"] != platform["boot_sha256"] or
            len(trials) != reg["trials"] or len(trials) != cloud["raw"]["rows"]):
        raise ValueError("CPU placement, boot or trial count mismatch")
    result = score(plan, trials)
    if args.verify:
        if json.loads((HERE / "results.json").read_bytes()) != result:
            raise ValueError("results differ")
        print(f"Verified {len(trials)} benchmark processes and {len(trials) * len(plan['cells'])} cell measurements.")
    else:
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
