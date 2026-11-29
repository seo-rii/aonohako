"""Reconcile continuous caller timelines, live verdicts and charged target CPU."""
import argparse
import base64
from fractions import Fraction
import importlib.util
import json
from pathlib import Path
import sys
import tarfile

from prepare import HERE, PARENT, plan as frozen_plan, read, sha


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    sys.modules[name] = module
    return module


for study in ("gce-v13-edit-live", "gce-v13-coin-live", "gce-v13-edit-live-verdicts",
              "gce-v13-edit-cutoff-cost", "gce-v13-coin-discount"):
    sys.path.append(str(HERE.parent / study))
load("discount_schedule", HERE.parent / "gce-v13-coin-discount/cutoff.py")
cutoff = load("caller_cutoff", PARENT / "cutoff.py")
from coin_panel import request
from coin_results import arm_results
from paired_receipts import checked_rows, require

FREEZE = "d6b733ee20cf8bd9d106f74e252be308c95833d0"
REGISTRATION = "0e2d9910c6845a00b73500cdf7ff819c1b5f735b485c346e361600279c9dcedb"
ARMS = ("native", "baseline", "adaptive")


def registered(payload):
    reg = read(HERE / "registration.json")
    plan = frozen_plan()
    parent = read(PARENT / "registration.json")
    require(sha((HERE / "registration.json").read_bytes()) == REGISTRATION and
            read(HERE / "plan.json") == plan and reg["payload"] == {
                **parent["payload"], "plan.json": sha((HERE / "plan.json").read_bytes()),
                "guest.py": sha((HERE / "guest.py").read_bytes())}, "different registered plan, clock or guest")
    artifacts = {}
    if payload:
        require(sha(payload.read_bytes()) == reg["archive_sha256"], "different guest payload")
        with tarfile.open(payload) as archive:
            files = {item.name: archive.extractfile(item).read() for item in archive}
        require({k: sha(v) for k, v in files.items()} == reg["payload"], "different guest member")
        for solver, digest in plan["binaries"].items():
            blob = files["bin/" + solver]
            require(sha(blob) == digest, "different submitted binary")
            artifacts[solver] = dict(name="Main", mode="exec", data_b64=base64.b64encode(blob).decode())
    return plan, reg, artifacts


def validate_timelines(rows, plan, phase):
    previous = 0
    for row, (_, order) in zip(rows, cutoff.orders(plan, phase), strict=True):
        require(list(row["timings"]) == order, "different arm order")
        for arm in order:
            timing = row["timings"][arm]
            start, encoded, end = (timing[k] for k in ("start", "encoded", "end"))
            calls = [arm]
            if row["routes"].get(arm) == "fallback":
                calls.append(arm + "_fallback")
            times = [previous, start, encoded]
            for label in calls:
                call = row["requests"][label]
                times.extend([call["begin"], call["returned"]])
            times.append(end)
            require(all(type(t) is int for t in times) and all(a < b for a, b in zip(times, times[1:])),
                    "overlapping or nonmonotonic caller or fallback timeline")
            previous = end


def nearest_rank(values, percent):
    return sorted(values)[(len(values) * percent + 99) // 100 - 1]


def costs(rows, arm):
    intervals = []
    encoding = first_http = fallback_http = receipt_wall_ms = stdout_bytes = 0
    for row in rows:
        timing, requests = row["timings"][arm], row["requests"]
        intervals.append(timing["end"] - timing["start"])
        encoding += timing["encoded"] - timing["start"]
        first_http += requests[arm]["returned"] - requests[arm]["begin"]
        fallback = requests.get(arm + "_fallback")
        if fallback:
            fallback_http += fallback["returned"] - fallback["begin"]
        for record in ([requests[arm], fallback] if fallback else [requests[arm]]):
            receipt_wall_ms += record["receipt"]["wall_time_ms"]
            stdout_bytes += len(record["stdout"].encode())
    whole = sum(intervals)
    return dict(rows=len(rows), total_ns=whole, median_ns=nearest_rank(intervals, 50),
                p95_ns=nearest_rank(intervals, 95), base64_ns=encoding, initial_http_ns=first_http,
                fallback_http_ns=fallback_http, request_setup_and_routing_ns=whole-encoding-first_http-fallback_http,
                sum_reported_target_wall_ms=receipt_wall_ms, streamed_stdout_bytes=stdout_bytes)


def summarize(rows):
    wall = {arm: costs(rows, arm) for arm in ARMS}
    stats = {arm: arm_results(rows, arm) for arm in ARMS[1:]}
    cpu = {arm: stats[arm]["total_cpu_ns"] for arm in stats}
    cpu["native"] = stats["baseline"]["native_comparison_cpu_ns"]
    for arm in ARMS:
        wall[arm]["over_native"] = str(Fraction(wall[arm]["total_ns"], wall["native"]["total_ns"]))
    ratio = Fraction(wall["adaptive"]["total_ns"], wall["baseline"]["total_ns"])
    routes = stats["adaptive"]["routes"]
    direct = len(rows) - routes["fallback"]
    baseline_direct = len(rows) - stats["baseline"]["routes"]["fallback"]
    retained = Fraction(direct, baseline_direct) if baseline_direct else None
    return dict(trials=len(rows), requests=sum(len(r["requests"]) for r in rows), caller=wall,
                adaptive_over_baseline_wall=str(ratio),
                adaptive_over_baseline_cpu=str(Fraction(cpu["adaptive"], cpu["baseline"])), target_cpu_ns=cpu,
                direct_retained=str(retained) if retained is not None else None, **stats)


def replay(payload=None):
    plan, reg, artifacts = registered(payload)
    hosts = read(HERE / "evidence/infrastructure.json")
    prior = read(PARENT / "evidence/infrastructure.json")
    require(set(hosts) == {"primary", "repeat"} and all(
        len({h[key] for h in [*hosts.values(), *prior.values()]}) == 4
        for key in ("boot_sha256", "boot_disk_id", "instance_id")), "duplicate host")
    result = {}
    pooled_grid = []
    pooled_focus = []
    for phase, host in hosts.items():
        rows = checked_rows(phase, host, plan, reg, artifacts, evidence=HERE / "evidence", freeze=FREEZE,
                            routing=cutoff, request=request, fixture_stdout=lambda solver, expected: expected,
                            immediate_fallback=True)
        validate_timelines(rows, plan, phase)
        grid = [r for r in rows if r["cell"][1] != plan["protocol"]["target"]]
        focus = [r for r in rows if r["cell"][1] == plan["protocol"]["target"]]
        require(len(grid) == 96 and len(focus) == 7, "lost grid or historical 17 ms trial")
        pooled_grid.extend(grid)
        pooled_focus.extend(focus)
        g = summarize(grid)
        adaptive = g["adaptive"]
        live_timeouts = sum(r["routes"]["adaptive"] == "timed_out" and
                            r["requests"]["adaptive"]["receipt"]["work_measurement_execution"]["termination_source"]
                            == "durante_work_clock" for r in grid)
        qualifies = (Fraction(g["adaptive_over_baseline_wall"]) <= Fraction(95, 100) and
                     g["direct_retained"] is not None and Fraction(g["direct_retained"]) >= Fraction(9, 10) and
                     adaptive["direct_wrong"] == adaptive["direct_on_mixed_cells"] == 0 and
                     adaptive["routes"]["accepted"] > 0 and live_timeouts > 0)
        by_route = {}
        for arm in ARMS[1:]:
            by_route[arm] = {route: costs([r for r in grid if r["routes"][arm] == route], arm)
                             for route in sorted(g[arm]["routes"])}
        result[phase] = dict(grid=g, focus=summarize(focus), by_grid_route=by_route,
                             grid_inflight_direct_timeouts=live_timeouts, grid_qualifies=qualifies)
    # Inspect native variability across all six replicates in each prospective cell.
    result["combined_accuracy"] = {}
    for panel, combined in (("grid", pooled_grid), ("focus", pooled_focus)):
        result["combined_accuracy"][panel] = {}
        for arm in ARMS[1:]:
            stats = arm_results(combined, arm)
            result["combined_accuracy"][panel][arm] = {k: stats[k] for k in (
                "routes", "native", "direct_wrong", "mixed_native_cells", "direct_on_mixed_cells",
                "fallback_disagreements")}
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--payload", type=Path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    result = replay(args.payload)
    if args.verify:
        require(json.loads(json.dumps(result)) == read(HERE / "results.json"), "different published results")
        print("Verified both complete caller timelines and verdicts in 206 trials.")
    else:
        print(json.dumps(result, indent=2))
