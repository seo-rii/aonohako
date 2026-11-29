"""Verify the controller change against the paired native and enrolled pre-fix services."""
import argparse
from collections import Counter
import json
from pathlib import Path
import tarfile

from prepare import HERE, PREVIOUS, NAMES, derive, encode, load, ordinary, sha
from replay_pilot import AC, PHASES, TLE, WA, attempts, check_registration, collect, first_attempt, require
from score_dc import receipt as ordinary_receipt

FREEZE = "0656acae89964dedd7d845dd575043db26e69c6f"
REGISTRATION = "9631459d67aeb4b5cfd4a9167e4b335b718ec8e7dc30a3b30398005bcb77def4"
RE = "Runtime Error"


def exit_clock(clock, binding, ms):
    require(clock["version"] == 1 and clock["metric"] == "model_weighted_nanoseconds_v1" and
            clock["model_binding"] == binding and clock["budget"] == ms * 1_000_000, "wrong failed-exit clock")
    if clock["state"] == "observed":
        p = clock["progress"]
        require(all(type(p[k]) is int and 0 <= p[k] < 2**64 for k in ("instructions", "movs_bytes", "stos_bytes")) and
                p.get("overflow_mask", 0) == 0, "bad failure progress")
    else:
        require(clock["state"] == "unavailable" and "progress" not in clock, "wrong unavailable clock")


def exit_confirmation(receipt, model, ms, raw_ms):
    cpu = receipt["raw_cpu_time_ns"]
    require(receipt["version"] == 3 and receipt["reason"] == "nonzero_exit_cpu_exceeds_nominal" and
            receipt["measured_verdict"] == RE and receipt["measured_exit_code"] == 1 and
            receipt["termination_source"] == "exit_code" and receipt["nominal_time_ns"] == ms * 1_000_000 and
            type(cpu) is int and ms * 1_000_000 < cpu <= raw_ms * 1_000_000, "bad nonzero exit confirmation")
    exit_clock(receipt["clock"], model["binding"], ms)
    return cpu


def receipt(plan, cell, arm, response, stdout, events, *, allow_timeout_prefix):
    key, solver, ms, _ = cell
    if not solver.endswith("_nonzero"):
        return ordinary_receipt(plan, cell, "native" if arm == "native" else "candidate", response, stdout, events,
                                allow_timeout_prefix=allow_timeout_prefix)
    status = response["status"]
    golden = plan["inputs"][key]["expected_stdout"]
    require((status == RE and stdout == golden and response["exit_code"] == 1) or
            (status == TLE and golden.startswith(stdout)), "nonzero contestant final verdict or stdout")
    model = plan["models"]["candidate"]
    raw_ms = plan["protocol"]["raw_limits"]["cpu_time_ms"]
    calls = attempts(events)
    meta = response.get("work_measurement_confirmation")
    cpu, version = None, None
    if calls == ["measured"]:
        require(arm != "native" and ms == 96 and meta is None and status == RE and
                response["verdict_source"] == "durante_judge", "bad direct nonzero exit")
        j, execution = response["work_measurement_judgment"], response["work_measurement_execution"]
        require(j["verdict"] == RE and j["state"] == execution["state"] == "failed" and
                j["termination_source"] == execution["termination_source"] == "exit_code" and
                j["nominal_time_ms"] == execution["nominal_limits"]["time_ms"] == ms and
                "output_matches" not in execution, "unverified failed contestant exit")
        exit_clock(execution["clock"], model["binding"], ms)
        cpu = response.get("raw_cpu_time_ns", response["cpu_time_ns"])
        require(0 < cpu <= raw_ms * 1_000_000, "missing measured scheduled CPU")
        route = "direct"
    else:
        require(not any(k in response for k in ("work_measurement", "work_measurement_execution", "work_measurement_judgment")) and
                response["verdict_source"] == ("exit_code" if status == RE else "cpu_time"), "expected native final judgment")
        if calls == ["native"]:
            require(meta is None and (arm == "native" or ms == 1000), "unregistered native path")
            route = "native"
        else:
            require(calls == ["measured", "native"] and ms == 96 and arm != "native" and meta is not None,
                    "expected two separate contestant executions")
            version = meta["version"]
            if version == 3:
                require(arm == "candidate", "old controller produced a corrected receipt")
                cpu = exit_confirmation(meta, model, ms, raw_ms)
            else:
                cpu = first_attempt(meta, model, ms, raw_ms)
            route = "confirmed"
    return dict(route=route, verdict=status, version=version, first_cpu_ns=cpu, final_cpu_ns=response["cpu_time_ns"])


def summarize(plan, pairs):
    failures, cells, boots = [], [], {}
    for boot in PHASES:
        nonzero = Counter()
        false_direct = 0
        cost = {a: dict(target_cpu_ns=0, elapsed_ns=0, native_disagreements=0) for a in plan["protocol"]["arms"]}
        native_mixed = []
        for cell in plan["protocol"]["cells"]:
            key, solver, ms, mode = cell
            series = [pairs[boot, i, *cell] for i in range(3)]
            if solver.endswith("_nonzero") and ms == 96:
                labels = {pairs[b, i, *cell]["native"]["verdict"] for b in PHASES for i in range(3)}
                if len(labels) > 1:
                    native_mixed.append([key, solver])
                for item in series:
                    for arm, response in item.items():
                        extra = response["first_cpu_ns"] if response["route"] == "confirmed" else 0
                        cost[arm]["target_cpu_ns"] += response["final_cpu_ns"] + extra
                        cost[arm]["elapsed_ns"] += response["elapsed_ns"]
                        cost[arm]["native_disagreements"] += response["verdict"] != item["native"]["verdict"]
                    old, new = item["baseline"], item["candidate"]
                    if old["route"] == "direct" and labels == {TLE}:
                        false_direct += 1
                    if ((len(labels) == 1 and new["verdict"] not in labels) or
                            (len(labels) > 1 and new["route"] == "direct") or
                            (old["route"] == "direct" and old["first_cpu_ns"] > ms * 1_000_000 and new["version"] != 3) or
                            (new["route"] == "direct" and new["first_cpu_ns"] > ms * 1_000_000)):
                        failures.append([boot, cell, "unsafe nominal nonzero decision"])
                    nonzero[new["route"], new["version"], new["verdict"]] += 1
                cells.append(dict(boot=boot, key=key, solver=solver, unanimous_native=len(labels) == 1, trials=series))
            else:
                if solver.endswith("_nonzero"):
                    expected = ("native", RE)
                elif solver in ("pointer_off_by_one", "component_scan"):
                    expected = ("confirmed", WA if solver == "pointer_off_by_one" else TLE)
                else:
                    expected = ("direct", WA if mode == "wrong" else AC)
                for v in series:
                    if v["native"]["verdict"] != expected[1] or any((v[a]["route"], v[a]["verdict"]) != expected for a in ("baseline","candidate")):
                        failures.append([boot, cell, "control verdict or route"])
        boots[boot] = dict(corrected_routes={f"{r}:{v}:{s}": n for (r,v,s),n in sorted(nonzero.items())},
                           original_false_direct_on_unanimous_tle=false_direct, mixed_native_cells=native_mixed, cost=cost)
        if not false_direct or not all(nonzero[k] for k in (("direct",None,RE),("confirmed",3,RE),("confirmed",3,TLE))):
            failures.append([boot, "required pre-fix error or new decision route absent"])
    return dict(passes=not failures, failures=failures, boots=boots, nominal=cells,
                total_requests=sum(len(v) for v in pairs.values()))


def replay(payload=None):
    reg = load(HERE / "registration.json")
    plan, parent = derive({n + "_nonzero": reg["payload"]["bin/" + n + "_nonzero"] for n in NAMES},
                          reg["payload"]["bin/re-controller"])
    check_registration(HERE, REGISTRATION, payload, plan, parent, generated_plan=encode(plan), request_builder=ordinary)
    files, old = reg["payload"], parent["payload"]
    added = {"bin/re-controller", "exit_panel.py", *("bin/" + n + "_nonzero" for n in NAMES)}
    require(files["exit_panel.py"] == sha((HERE / "exit_panel.py").read_bytes()) and
            set(files) == set(old) | added and
            {k for k in old if old[k] != files[k]} == {"guest.py", "plan.json"}, "different controller or worker environments")
    for boot in PHASES:
        with tarfile.open(HERE / "evidence" / (boot + ".tar.gz")) as source:
            require(all(row["endpoint"] == row["arm"] for row in map(json.loads, source.extractfile("output/trials.jsonl"))),
                    "request reached a different public arm")
    pairs = collect(plan, reg, folder=HERE, previous=PREVIOUS, freeze=FREEZE, allow_timeout_prefix=True, receipt_verifier=receipt)
    return summarize(plan, pairs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--payload", type=Path)
    parser.add_argument("--verify", action="store_true")
    a = parser.parse_args()
    result = replay(a.payload)
    if a.verify:
        require(result == load(HERE / "results.json"), "different reference results")
        print(f'Verified {result["total_requests"]} public requests; qualification passed: {result["passes"]}')
    else:
        print(json.dumps(result, indent=2))
