"""Verify 774 ordinary HTTP judgments and reproduce the 39 ms enrollment decision."""
import argparse
from collections import Counter
import json
import sys
import tarfile

from prepare_size import HERE, PRIOR, encode, make_plan, ordinary, read, roles, sha

sys.path.insert(0, str(PRIOR))
from prepare import NAMES, derive as exit_plan
from replay import receipt as retained_receipt
from replay_pilot import AC, WA, TLE, PHASES, check_registration, collect, first_attempt, receipt_route, require
from score_completed import completed_cpu

FREEZE = "3990c29d697643dbdff83571779bd976b467315b"
REGISTRATION = "8f7d3364a2fe50cf31d8545247d0b0a803ff02c74ce2205a78759b5e20a2b3dc"
RE = "Runtime Error"


def plan_and_roles(reg):
    spec = read("protocol.json")
    cases = read("cases.json")
    parent = json.loads((PRIOR / "registration.json").read_bytes())
    files = parent["payload"]
    previous, _ = exit_plan({s + "_nonzero": files["bin/" + s + "_nonzero"] for s in NAMES}, files["bin/re-controller"])
    require(sha(encode(previous)) == files["plan.json"] and parent["archive_sha256"] == spec["parent_archive_sha256"],
            "different #229 registration")
    plan = make_plan(previous, reg["payload"]["bin/hop_count"], spec, cases)
    role_files = read("reference_roles.json")
    candidates = {}
    for role in ("controller", "worker"):
        name = role + "-env.json"
        original = (json.dumps(role_files[role], sort_keys=True, indent=2) + "\n").encode()
        require(sha(original) == files[name] == reg["payload"][name], "original role changed")
        candidates[role] = roles(original, cases, role == "controller")
        require(sha(candidates[role]) == reg["payload"]["size-" + name], "seventeen-case role changed")
    changed = {k for k in files if files[k] != reg["payload"].get(k)}
    require(changed == {"guest.py", "plan.json"} and
            set(reg["payload"]) - set(files) == {"paths_roles.py", "size-controller-env.json", "size-worker-env.json", "bin/hop_count"} and
            reg["payload"]["paths_roles.py"] == sha((HERE / "paths_roles.py").read_bytes()) and
            reg["payload"]["bin/re-controller"] == spec["public_controller_sha256"], "different package or controller")
    return plan, parent, candidates


def receipt(plan, cell, arm, response, stdout, events, *, allow_timeout_prefix):
    key, solver, ms, _ = cell
    meta = response.get("work_measurement_confirmation")
    if not key.startswith("paths-"):
        profile = "native" if arm == "native" else "candidate"
        row = retained_receipt(plan, cell, profile, response, stdout, events, allow_timeout_prefix=allow_timeout_prefix)
    else:
        enrolled = arm == "candidate" and ms == 39
        member = "candidate" if enrolled else "native"
        incorrect = read("cases.json")[key]["incorrect_stdout"] if solver == "hop_count" else None
        v2 = meta is not None and meta["version"] == 2
        if v2:
            require(meta["measured_verdict"] == (WA if incorrect else AC), "incorrect first-attempt output decision")
        row = receipt_route(plan, cell, member, response, stdout, events, allow_timeout_prefix=True,
                            check_first=completed_cpu if v2 else first_attempt, solver_stdout=incorrect)
        if row["route"] == "direct":
            require(0 < response.get("raw_cpu_time_ns", row["final_cpu_ns"]) <= ms * 1_000_000,
                    "unguarded direct completion over nominal CPU")
    row["version"] = meta["version"] if meta else None
    row["virtual_ns"] = None
    measured = meta if meta else response.get("work_measurement_execution", {})
    clock = measured.get("clock", {})
    progress = clock.get("progress")
    if progress and clock["state"] == "observed":
        price = plan["models"]["candidate"]["policy"]
        numerator = (progress["instructions"] * price["instruction_ns_numerator"] +
                     (progress["movs_bytes"] + progress["stos_bytes"]) * price["rep_byte_ns_numerator"])
        row["virtual_ns"] = (numerator + price["ns_denominator"] - 1) // price["ns_denominator"]
    return row


def route(row):
    return "v" + str(row["version"]) if row["version"] else row["route"]


def counts(values):
    return dict(sorted(Counter(values).items()))


def target_cell(series, expected_slow=False):
    native = [m[a]["verdict"] for m in series for a in ("native", "baseline")]
    observed = [m["candidate"] for m in series]
    labels = set(native)
    failures = []
    if any(m[a]["route"] != "native" for m in series for a in ("native", "baseline")):
        failures.append("a native control was enrolled")
    if any(r["route"] not in ("direct", "confirmed") for r in observed):
        failures.append("candidate was not enrolled")
    if len(labels) == 1 and any(r["verdict"] not in labels for r in observed):
        failures.append("candidate disagreed with unanimous native verdict")
    if len(labels) > 1 and any(r["route"] != "confirmed" for r in observed):
        failures.append("direct verdict on mixed native controls")
    if expected_slow and (labels != {TLE} or any(r["verdict"] != TLE or r["route"] != "confirmed" for r in observed)):
        failures.append("known large block8 disagreement did not yield unanimous and confirmed TLE")
    return dict(native=counts(native), candidate=counts(route(r) + "/" + r["verdict"] for r in observed),
                paired_disagreements={a: sum(m["candidate"]["verdict"] != m[a]["verdict"] for m in series)
                                      for a in ("native", "baseline")},
                complete_virtual_ns=[r["virtual_ns"] for r in observed if r["virtual_ns"] is not None]), failures


def summarize(plan, pairs):
    spec = read("protocol.json")
    boots = {}
    for boot in PHASES:
        failures, nominal, ample, verification = [], {}, {}, {}
        for cell in plan["protocol"]["cells"]:
            key, solver, ms, mode = cell
            name = "/".join(map(str, cell[:3]))
            values = [pairs[(boot, repetition, *cell)] for repetition in range(3)]
            if key in spec["sizes"] and ms == 39:
                nominal[name], issues = target_cell(values, key == "paths-large" and solver == "block8")
                failures.extend([name, issue] for issue in issues)
            elif key in spec["sizes"]:
                records = [r for m in values for r in m.values()]
                if any(r["route"] != "native" for r in records):
                    failures.append([name, "limit did not remain native-only"])
                if ms == 1000:
                    if any(r["verdict"] != (WA if solver == "hop_count" else AC) for r in records):
                        failures.append([name, "ample native verdict or oracle"])
                    ample[name] = {arm: [m[arm]["final_cpu_ns"] for m in values] for arm in plan["protocol"]["arms"]}
                else:
                    verification[name] = counts(route(r) + "/" + r["verdict"] for r in records)
            else:
                expected = {"pointer_off_by_one": ("v2", WA), "component_scan": ("v1", TLE),
                            "pointer_nonzero": ("v3", TLE), "block_jumps_nonzero": ("direct", RE)}.get(solver, ("direct", AC))
                for m in values:
                    if (m["native"]["route"], m["native"]["verdict"]) != ("native", expected[1]) or any(
                        (route(m[a]), m[a]["verdict"]) != expected for a in ("baseline", "candidate")):
                        failures.append([name, "retained control verdict or route"])
                verification[name] = counts(route(m[a]) + "/" + m[a]["verdict"] for m in values for a in ("baseline", "candidate"))
        outcomes = {v for cell in nominal.values() for v in cell["candidate"]}
        if "direct/" + AC not in outcomes or not any(v.endswith("/" + WA) for v in outcomes):
            failures.append(["overall", "missing direct AC or genuine WA on new cases"])
        targets = [arms for k, arms in pairs.items() if k[0] == boot and k[2] in spec["sizes"] and k[4] == 39]
        costs = {}
        for arm in plan["protocol"]["arms"]:
            rows = [v[arm] for v in targets]
            costs[arm] = dict(caller_elapsed_ns=sum(r["elapsed_ns"] for r in rows),
                              target_cpu_ns=sum((r["first_cpu_ns"] or 0) + r["final_cpu_ns"] for r in rows),
                              judgments=counts(route(r) + "/" + r["verdict"] for r in rows))
        boots[boot] = dict(passes=not failures, failures=failures, nominal=nominal, nominal_cost=costs,
                           ample_native_cpu_ns=ample, retained_and_neighbor=verification,
                           routes=counts(route(r) for k, arms in pairs.items() if k[0] == boot for r in arms.values()))
    return dict(passes=all(b["passes"] for b in boots.values()), requests=sum(len(v) for v in pairs.values()), boots=boots)


def replay(payload=None):
    reg = read("registration.json")
    plan, parent, role_files = plan_and_roles(reg)
    check_registration(HERE, REGISTRATION, payload, plan, parent, request_builder=ordinary, generated_plan=encode(plan))
    for boot in PHASES:
        with tarfile.open(HERE / "evidence" / (boot + ".tar.gz")) as src:
            host = json.load(src.extractfile("output/platform.json"))
            require(host["public_controller_sha256"] == reg["payload"]["bin/re-controller"], "wrong serving controller")
            require(all(r["arm"] == r["endpoint"] for r in map(json.loads, src.extractfile("output/trials.jsonl"))),
                    "different public endpoint")
    pairs = collect(plan, reg, folder=HERE, previous=PRIOR, freeze=FREEZE, allow_timeout_prefix=True, receipt_verifier=receipt)
    return summarize(plan, pairs), role_files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--payload", type=lambda p: HERE.joinpath(p).resolve())
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--controller-env", action="store_true")
    output.add_argument("--worker-env", action="store_true")
    output.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    result, role_files = replay(args.payload)
    if args.verify:
        require(result == read("results.json"), "published results differ")
        print("Verified", result["requests"], "registered public requests; qualification", result["passes"])
    elif args.controller_env or args.worker_env:
        require(result["passes"], "seventeen-case qualification failed")
        sys.stdout.buffer.write(role_files["controller" if args.controller_env else "worker"])
    else:
        sys.stdout.buffer.write(encode(result))


if __name__ == "__main__":
    main()
