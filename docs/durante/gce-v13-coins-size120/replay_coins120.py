"""Replay the registered 120 ms coin judgments and gate the twenty-case role exports."""
import argparse
import json
from statistics import median
import sys
import tarfile

from prepare_coins120 import HERE, PRIOR, candidate, encode, make_plan, ordinary, read, sha
from replay_size import (AC, WA, TLE, RE, PHASES, check_registration, collect, completed_cpu, counts,
                         first_attempt, plan_and_roles as prior_plan, receipt as prior_receipt,
                         receipt_route, require, route, target_cell)
from time_accuracy import estimate_ns

FREEZE = "a5ceaf4ac970e7c4026d59664fccb0821de86558"
REGISTRATION = "1a64c298f156f4eed01983160e854306d84059e7c22c9bc08523decaac7f4fdf"


def plan_and_roles(reg):
    parent = json.loads((PRIOR / "registration.json").read_bytes())
    previous, _, originals = prior_plan(parent)
    spec, cases = read("protocol.json"), read("cases.json")
    files = reg["payload"]
    require(parent["archive_sha256"] == spec["parent_archive_sha256"] and
            sha(encode(previous)) == parent["payload"]["plan.json"], "different #230 package")
    roles = {role: candidate(data, cases, role == "controller") for role, data in originals.items()}
    for role, data in originals.items():
        key = role + "-env.json"
        require(sha(data) == files[key] == parent["payload"]["size-" + key] and
                sha(roles[role]) == files["size-" + key], "changed native or enrolled roles")
    allowed = {"controller-env.json", "worker-env.json", "size-controller-env.json", "size-worker-env.json", "plan.json"}
    require(set(files) == set(parent["payload"]) | {"bin/greedy"} and
            {key for key, value in parent["payload"].items() if value != files[key]} == allowed,
            "unexpected change to public runtime or submission")
    return make_plan(previous, files["bin/greedy"]), parent, roles


def receipt(plan, cell, arm, response, stdout, events, *, allow_timeout_prefix):
    key, solver, ms, _ = cell
    if not key.startswith("coins-"):
        return prior_receipt(plan, cell, "native" if arm == "native" else "candidate", response, stdout, events,
                             allow_timeout_prefix=allow_timeout_prefix)
    member = "candidate" if arm == "candidate" and ms == 120 else "native"
    wrong = read("cases.json")[key]["incorrect_stdout"] if solver == "greedy" else None
    return coin_receipt(plan, cell, member, response, stdout, events, allow_timeout_prefix, wrong)


def coin_receipt(plan, cell, member, response, stdout, events, allow_timeout_prefix, wrong):
    ms = cell[2]
    meta = response.get("work_measurement_confirmation")
    version = meta["version"] if meta else None
    if version == 2:
        require(meta["measured_verdict"] == (WA if wrong else AC), "first-attempt coin verdict")
    row = receipt_route(plan, cell, member, response, stdout, events, allow_timeout_prefix=allow_timeout_prefix,
                        check_first=completed_cpu if version == 2 else first_attempt, solver_stdout=wrong)
    if row["route"] == "direct":
        require(0 < response.get("raw_cpu_time_ns", row["final_cpu_ns"]) <= ms * 1_000_000,
                "unguarded direct decision above nominal CPU")
    row["version"] = version
    row["virtual_ns"] = estimate_ns(plan, member, response)
    if version == 1:
        policy = plan["models"][member]["policy"]
        counts = meta["clock"]["progress"]
        numerator = (counts["instructions"] * policy["instruction_ns_numerator"] +
                     (counts["movs_bytes"] + counts["stos_bytes"]) * policy["rep_byte_ns_numerator"])
        den = policy["ns_denominator"]
        row["crossed_prefix_ns"] = (numerator + den - 1) // den
    return row


def candidate_cell(series, large_bundles):
    record, failures = target_cell(series)
    record["crossed_prefix_ns"] = [m["candidate"]["crossed_prefix_ns"] for m in series
                                   if "crossed_prefix_ns" in m["candidate"]]
    if large_bundles and any(row[arm]["verdict"] != AC for row in series for arm in ("native", "baseline", "candidate")):
        failures.append("large bundles did not receive unanimous native and candidate AC")
    return record, failures


def complete_clock_accuracy(nominal, repetitions):
    # A cutoff contributes only a prefix. Require a full observation for every repetition.
    ratios = [c["complete_virtual_to_native"] for c in nominal.values()
              if len(c["complete_virtual_ns"]) == repetitions]
    return dict(counted_cells=len(ratios), censored_cells=len(nominal) - len(ratios),
                within_20_percent=sum(0.8 <= ratio <= 1.2 for ratio in ratios),
                median_abs_relative_error=median(abs(ratio - 1) for ratio in ratios) if ratios else None)


def summarize(plan, pairs):
    boots, cases = {}, read("cases.json")
    retained = {"component_scan": ("v1", TLE), "pointer_off_by_one": ("v2", WA),
                "pointer_nonzero": ("v3", TLE), "block_jumps_nonzero": ("direct", RE)}
    for boot in PHASES:
        nominal, ample, controls, failures, target = {}, {}, {}, [], []
        for cell in plan["protocol"]["cells"]:
            key, solver, ms, _ = cell
            name = f"{key}/{solver}/{ms}"
            series = [pairs[boot, rep, *cell] for rep in range(3)]
            all_rows = [r for m in series for r in m.values()]
            if key in cases and ms == 120:
                target.extend(series)
                nominal[name], issues = candidate_cell(series, key == "coins-large" and solver == "bundles")
                failures.extend([name, msg] for msg in issues)
            elif key in cases:
                if any(r["route"] != "native" for r in all_rows):
                    failures.append([name, "unregistered limit was enrolled"])
                if ms == 1000:
                    if any(r["verdict"] != (WA if solver == "greedy" else AC) for r in all_rows):
                        failures.append([name, "ample-limit verdict"])
                    ample[name] = {arm: [m[arm]["final_cpu_ns"] for m in series] for arm in plan["protocol"]["arms"]}
                if ms == 80 and any(r["verdict"] != TLE for r in all_rows):
                    failures.append([name, "tight large bundles control did not time out"])
                controls[name] = counts(route(r) + "/" + r["verdict"] for r in all_rows)
            else:
                expected = retained.get(solver, ("direct", AC))
                if key == "paths-large":
                    expected = ("v2", AC)
                if (key, solver) == ("3610093", "bundles"):
                    expected = ("v1", TLE)
                if any(m["native"]["route"] != "native" or m["native"]["verdict"] != expected[1] or
                       any((route(m[a]), m[a]["verdict"]) != expected for a in ("baseline", "candidate"))
                       for m in series):
                    failures.append([name, "retained public verdict or route"])
                controls[name] = counts(route(m[a]) + "/" + m[a]["verdict"] for m in series for a in ("baseline", "candidate"))
        outcomes = {(r["candidate"]["route"], r["candidate"]["verdict"]) for r in target}
        if ("direct", AC) not in outcomes or ("direct", WA) not in outcomes:
            failures.append(["overall", "required direct AC and genuine direct WA"])
        costs = {}
        for arm in plan["protocol"]["arms"]:
            rows = [m[arm] for m in target]
            costs[arm] = dict(caller_elapsed_ns=sum(r["elapsed_ns"] for r in rows),
                              target_cpu_ns=sum(r["final_cpu_ns"] + (r["first_cpu_ns"] or 0) for r in rows),
                              judgments=counts(route(r) + "/" + r["verdict"] for r in rows))
        for name, cell in nominal.items():
            ample_name = name.removesuffix("/120") + "/1000"
            native_cpu = median(x for arm in ample[ample_name].values() for x in arm)
            complete = cell["complete_virtual_ns"]
            cell["ample_native_median_ns"] = native_cpu
            cell["complete_virtual_to_native"] = median(complete) / native_cpu if complete else None
        boots[boot] = dict(passes=not failures, failures=failures, nominal=nominal, nominal_cost=costs,
                           ample_native_cpu_ns=ample, controls=controls,
                           complete_clock_accuracy=complete_clock_accuracy(nominal, plan["protocol"]["repetitions"]))
    return dict(passes=all(b["passes"] for b in boots.values()), requests=sum(len(v) for v in pairs.values()), boots=boots)


def replay(payload=None):
    reg = read("registration.json")
    plan, parent, roles = plan_and_roles(reg)
    check_registration(HERE, REGISTRATION, payload, plan, parent, request_builder=ordinary, generated_plan=encode(plan))
    for boot in PHASES:
        with tarfile.open(HERE / "evidence" / (boot + ".tar.gz")) as src:
            host = json.load(src.extractfile("output/platform.json"))
            require(host["public_controller_sha256"] == reg["payload"]["bin/re-controller"] and
                    all(r["endpoint"] == r["arm"] for r in map(json.loads, src.extractfile("output/trials.jsonl"))),
                    "serving controller or endpoint changed")
    pairs = collect(plan, reg, folder=HERE, previous=PRIOR, freeze=FREEZE, allow_timeout_prefix=True, receipt_verifier=receipt)
    return summarize(plan, pairs), roles


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--payload", type=lambda p: HERE.joinpath(p).resolve())
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--controller-env", action="store_true")
    output.add_argument("--worker-env", action="store_true")
    output.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    result, roles = replay(args.payload)
    if args.verify:
        require(result == read("results.json"), "published results differ")
        print("Verified", result["requests"], "registered public requests; qualification", result["passes"])
    elif args.controller_env or args.worker_env:
        require(result["passes"], "twenty-case qualification failed")
        sys.stdout.buffer.write(roles["controller" if args.controller_env else "worker"])
    else:
        sys.stdout.buffer.write(encode(result))


if __name__ == "__main__":
    main()
