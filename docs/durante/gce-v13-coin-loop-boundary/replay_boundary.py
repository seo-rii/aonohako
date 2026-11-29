"""Verify the two registered modular-coin deadlines before exporting either role."""
import argparse
import json
from statistics import median
import sys
import tarfile

from prepare_boundary import HERE, PRIOR, candidate, encode, make_plan, ordinary, read, sha
from replay_coins120 import (
    AC, TLE, WA, PHASES, check_registration, coin_receipt, collect, counts,
    plan_and_roles as previous_plan, receipt as previous_receipt, require, route, target_cell,
)

FREEZE = "0e22b314073872d00db5bc35fb96547c136d9da2"
REGISTRATION = "64158b33241bfa17bbc0d52e633c44f4d1645eb00118507a588a07c35dc12161"
CASE = "loop-large-modular"
NEIGHBOR = "loop-large-modular-newline"
LIMITS = (27, 48)
RETAINED = {
    ("coins-small", "residue", 120): ("direct", AC),
    ("coins-large", "bundles", 120): ("v1", AC),
    ("3610093", "bundles", 48): ("v1", TLE),
    ("paths-small", "radix", 39): ("direct", AC),
}


def verify_role(before, after, stdin_hash, public):
    original, updated = map(json.loads, (before, after))
    key = "AONOHAKO_DURANTE_JUDGE_CASES"
    old, new = (json.loads(role.pop(key)) for role in (original, updated))
    template = old["cases"][-1]
    require(original == updated and template["problem_id"] == "minimum-coins-pilot"
            and template["source_language"] == "CPP20" and template["time_ms"] == 120
            and len(old["cases"]) == 20 and old["schema"] == (2 if public else 1)
            and template.get("confirm_completed_cpu") == (True if public else None),
            "unexpected parent role")
    additions = [dict(template, stdin_sha256=stdin_hash, time_ms=ms) for ms in LIMITS]
    require(new == dict(old, cases=old["cases"] + additions), "scope exceeds two exact deadlines")


def registration_and_roles(payload):
    reg = read("registration.json")
    parent = json.loads((PRIOR / "registration.json").read_bytes())
    old_plan, _, roles = previous_plan(parent)
    require(parent["archive_sha256"] == read("protocol.json")["parent_archive_sha256"]
            and sha(encode(old_plan)) == parent["payload"]["plan.json"], "different parent study")
    plan = make_plan(old_plan)
    files, previous_files = reg["payload"], parent["payload"]
    updated = {}
    changed = {"plan.json"}
    for role, prior in roles.items():
        public = role == "controller"
        name = role + "-env.json"
        data = candidate(prior, public)
        verify_role(prior, data, read("cases.json")[CASE]["input_sha256"], public)
        require(sha(prior) == files[name] == previous_files["size-" + name]
                and sha(data) == files["size-" + name], "registered role differs")
        changed.update((name, "size-" + name))
        updated[role] = data
    require(set(files) == set(previous_files)
            and {k for k in files if files[k] != previous_files[k]} == changed,
            "unexpected change to the registered controller, guest or solvers")
    check_registration(HERE, REGISTRATION, payload, plan, parent, request_builder=ordinary, generated_plan=encode(plan))
    return plan, reg, updated


def receipt(plan, cell, arm, response, stdout, events, *, allow_timeout_prefix):
    name, solver, ms, _ = cell
    if name not in (CASE, NEIGHBOR):
        previous_arm = "native" if arm == "native" else "candidate"
        return previous_receipt(plan, cell, previous_arm, response, stdout, events, allow_timeout_prefix=allow_timeout_prefix)
    enrolled = name == CASE and ms in LIMITS and arm == "candidate"
    incorrect = read("cases.json")[name]["incorrect_stdout"] if solver == "greedy" else None
    return coin_receipt(plan, cell, "candidate" if enrolled else "native", response, stdout, events,
                        allow_timeout_prefix, incorrect)


def check_target(solver, ms, series):
    summary, failures = target_cell(series)
    expected = WA if solver == "greedy" else AC
    if solver == "bundles" and ms == LIMITS[0]:
        expected = TLE
    if any(r["verdict"] != expected for arms in series for r in arms.values()):
        failures.append("verdict differs from registered expectation")
    if expected == TLE and any(arms["candidate"]["route"] != "confirmed" for arms in series):
        failures.append("bundle timeout lacks native confirmation")
    summary["crossed_prefix_ns"] = [arms["candidate"]["crossed_prefix_ns"] for arms in series
                                    if "crossed_prefix_ns" in arms["candidate"]]
    return summary, failures


def summarize(plan, pairs):
    phases = {}
    for phase in PHASES:
        nominal, controls, ample, failures, target = {}, {}, {}, [], []
        for cell in plan["protocol"]["cells"]:
            name, solver, ms, _ = cell
            label = f"{name}/{solver}/{ms}"
            series = [pairs[phase, rep, *cell] for rep in range(plan["protocol"]["repetitions"])]
            if name == CASE and ms in LIMITS:
                record, issues = check_target(solver, ms, series)
                nominal[label] = record
                failures.extend([label, message] for message in issues)
                target.extend(series)
                continue
            rows = [r for arms in series for r in arms.values()]
            controls[label] = counts(route(r) + "/" + r["verdict"] for r in rows)
            if name in (CASE, NEIGHBOR):
                if any(r["route"] != "native" for r in rows):
                    failures.append([label, "unregistered input or deadline used the measured route"])
                expected = WA if solver == "greedy" else AC
                if ms == 26:
                    expected = TLE
                if any(r["verdict"] != expected for r in rows):
                    failures.append([label, "unexpected native control verdict"])
                if ms == 1000:
                    ample[solver] = {arm: [arms[arm]["final_cpu_ns"] for arms in series] for arm in series[0]}
            else:
                expected_route, verdict = RETAINED[name, solver, ms]
                if any(arms["native"]["route"] != "native" or arms["native"]["verdict"] != verdict
                       or any((route(arms[a]), arms[a]["verdict"]) != (expected_route, verdict)
                              for a in ("baseline", "candidate")) for arms in series):
                    failures.append([label, "retained route or verdict differs"])
        observed = [arms["candidate"] for arms in target]
        caller_ns = {arm: sum(arms[arm]["elapsed_ns"] for arms in target) for arm in plan["protocol"]["arms"]}
        outcomes = {(r["route"], r["verdict"]) for r in observed}
        if not {("direct", AC), ("direct", WA), ("confirmed", TLE)} <= outcomes:
            failures.append(["overall", "expected direct AC and WA and a native-confirmed timeout"])
        require(len(nominal) == 8 and len(controls) == 11 and len(ample) == 4,
                "incomplete registered boundary panel")
        phases[phase] = dict(passes=not failures, failures=failures, nominal=nominal, controls=controls,
                             ample_cpu_ns=ample, ample_native_median_ns={s: median(a["native"]) for s, a in ample.items()},
                             nominal_caller_elapsed_ns=caller_ns, candidate_judgments=counts(route(r) + "/" + r["verdict"] for r in observed))
    return dict(passes=all(p["passes"] for p in phases.values()), requests=sum(map(len, pairs.values())), boots=phases)


def replay(payload=None):
    plan, reg, roles = registration_and_roles(payload)
    infrastructure = read("evidence/infrastructure.json")
    for phase in PHASES:
        record = infrastructure[phase]
        copies, cleanup = record["independent_downloads"], record["independent_cleanup"]
        require(all(copies[k] == record["raw_sha256"] for k in ("first_sha256", "second_sha256", "remote_sha256"))
                and cleanup["instances"] == cleanup["disks"] == 404 and cleanup["key_absent"] is True,
                "independent downloads or guest cleanup disagree")
        with tarfile.open(HERE / "evidence" / (phase + ".tar.gz")) as src:
            host = json.load(src.extractfile("output/platform.json"))
            require(host["public_controller_sha256"] == reg["payload"]["bin/re-controller"]
                    and all(r["endpoint"] == r["arm"] for r in map(json.loads, src.extractfile("output/trials.jsonl"))),
                    "different public controller or HTTP endpoint")
    pairs = collect(plan, reg, folder=HERE, previous=PRIOR, freeze=FREEZE, allow_timeout_prefix=True, receipt_verifier=receipt)
    return summarize(plan, pairs), roles


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--payload", type=lambda path: HERE.joinpath(path).resolve())
    mode = cli.add_mutually_exclusive_group()
    for name in ("verify", "controller-env", "worker-env"):
        mode.add_argument("--" + name, action="store_true")
    args = cli.parse_args()
    result, roles = replay(args.payload)
    if args.verify:
        require(result == read("results.json"), "published result differs")
        print("Verified", result["requests"], "public requests; qualification", result["passes"])
    elif args.controller_env or args.worker_env:
        require(result["passes"], "both boots must pass before exporting the expanded roles")
        sys.stdout.buffer.write(roles["controller" if args.controller_env else "worker"])
    else:
        sys.stdout.buffer.write(encode(result))
