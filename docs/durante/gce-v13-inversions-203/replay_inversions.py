"""Replay the public inversion boundary, including both candidate and native confirmation launches."""
import argparse
from functools import cache
from pathlib import Path
import json
import sys
import tarfile

from prepare_inversions import HERE, PRIOR, derive, encode, ordinary, original, read, sha, spec, submissions
from replay_boundary import (AC, TLE, WA, PHASES, check_registration, coin_receipt, collect,
                             counts, receipt as retained_receipt, require, route, target_cell)

REGISTRATION = "19a4cb21cd7f22f29620d60a5314c883d26639d6361091be1147ae5a705a5d60"
FREEZE = "7516b801abec51b7ebea9ec8ae1ff526080f7316"


@cache
def settings():
    return spec()


@cache
def wrong_answer():
    return original()["cases"]["original-wrong"]["solver_stdout"]


def registered(payload=None):
    plan, parent, before, after = derive()
    reg = read(HERE / "registration.json")
    check_registration(HERE, REGISTRATION, payload, plan, parent, request_builder=ordinary, generated_plan=encode(plan))
    for role in before:
        name = role + "-env.json"
        require(sha(before[role]) == parent["payload"]["size-" + name] == reg["payload"][name] and
                sha(after[role]) == reg["payload"]["size-" + name], "unexpected role hashes")
    require(all(reg["payload"]["bin/" + solver] == digest for solver, digest in plan["binaries"].items())
            and reg["payload"]["controller"] == parent["payload"]["bin/re-controller"],
            "unexpected contestant or public controller")
    return plan, reg, after


def receipt(plan, cell, arm, response, stdout, events, *, allow_timeout_prefix):
    key, solver, ms, _ = cell
    s = settings()
    if key not in (s["case"], s["neighbor"]):
        member = "native" if arm == "native" else "candidate"
        return retained_receipt(plan, cell, member, response, stdout, events, allow_timeout_prefix=allow_timeout_prefix)
    enrolled = arm == "candidate" and key == s["case"] and ms == s["limit_ms"]
    return coin_receipt(plan, cell, "candidate" if enrolled else "native", response, stdout, events,
                        allow_timeout_prefix, wrong_answer() if solver in ("wrong", "radix-ties") else None)


def check_target(solver, rows, s):
    record, failures = target_cell(rows)
    expected = WA if solver in ("wrong", "radix-ties") else TLE if solver in s["slow"] else AC
    expected_route = "direct" if solver in s["direct"] else "confirmed"
    if any(r["verdict"] != expected for group in rows for r in group.values()):
        failures.append("expected stable native and candidate " + expected)
    if solver not in s["novel"] and any(group["candidate"]["route"] != expected_route for group in rows):
        failures.append("expected candidate route " + expected_route)
    record["crossed_prefix_ns"] = [r["candidate"]["crossed_prefix_ns"] for r in rows if "crossed_prefix_ns" in r["candidate"]]
    record["candidate_first_cpu_ns"] = [r["candidate"]["first_cpu_ns"] for r in rows]
    record["final_cpu_ns"] = {arm: [r[arm]["final_cpu_ns"] for r in rows] for arm in rows[0]}
    return record, failures


def summarize(plan, pairs):
    s = settings()
    boots = {}
    for phase in PHASES:
        nominal, ample, controls, failures = {}, {}, {}, []
        elapsed = {arm: 0 for arm in plan["protocol"]["arms"]}
        for cell in plan["protocol"]["cells"]:
            key, solver, ms, _ = cell
            label = "/".join(map(str, cell[:3]))
            rows = [pairs[phase, rep, *cell] for rep in range(plan["protocol"]["repetitions"])]
            samples = [r for group in rows for r in group.values()]
            if key == s["case"] and ms == s["limit_ms"]:
                nominal[solver], issues = check_target(solver, rows, s)
                for arm in elapsed:
                    elapsed[arm] += sum(row[arm]["elapsed_ns"] for row in rows)
                failures.extend([label, issue] for issue in issues)
                continue
            controls[label] = {a: counts(route(row[a]) + "/" + row[a]["verdict"] for row in rows) for a in rows[0]}
            if key in (s["case"], s["neighbor"]):
                expected = WA if solver in ("wrong", "radix-ties") else AC
                if any((r["route"], r["verdict"]) != ("native", expected) for r in samples):
                    failures.append([label, "unregistered request must remain native with expected verdict"])
                if ms == s["ample_ms"]:
                    ample[solver] = {arm: [row[arm]["final_cpu_ns"] for row in rows] for arm in rows[0]}
                continue
            wanted_route, expected = ("v1", TLE) if solver == "bundles" else ("direct", AC)
            if any((route(row[a]), row[a]["verdict"]) != ("native" if a == "native" else wanted_route, expected)
                   for row in rows for a in row):
                failures.append([label, "retained case changed route or verdict"])
        require(set(nominal) == set(ample) == set(submissions(s)) and len(controls) == len(submissions(s)) + 5,
                "incomplete holdouts or controls")
        boots[phase] = dict(passes=not failures, failures=failures, nominal=nominal, ample_native_cpu_ns=ample,
                            nominal_caller_elapsed_ns=elapsed, controls=controls)
    return dict(passes=all(b["passes"] for b in boots.values()), requests=sum(map(len, pairs.values())), boots=boots)


def replay(payload=None):
    plan, reg, roles = registered(payload)
    infra = read(HERE / "evidence/infrastructure.json")
    for phase in PHASES:
        record = infra[phase]
        copies, cleanup = record["independent_downloads"], record["independent_cleanup"]
        require(all(copies[k] == record["raw_sha256"] for k in ("first_sha256", "second_sha256", "remote_sha256"))
                and cleanup["instances"] == cleanup["disks"] == 404 and cleanup["key_absent"] is True,
                "independent download or resource cleanup mismatch")
        with tarfile.open(HERE / "evidence" / (phase + ".tar.gz")) as archive:
            require(all(row["endpoint"] == row["arm"] for row in map(json.loads, archive.extractfile("output/trials.jsonl"))),
                    "wrong HTTP endpoint")
    pairs = collect(plan, reg, folder=HERE, previous=PRIOR, freeze=FREEZE, allow_timeout_prefix=True, receipt_verifier=receipt)
    return summarize(plan, pairs), roles


def export(result, roles, role):
    require(result["passes"], "qualification failed; expanded settings withheld")
    return roles[role]


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--payload", type=Path)
    group = cli.add_mutually_exclusive_group()
    for mode in ("verify", "controller-env", "worker-env"):
        group.add_argument("--" + mode, action="store_true")
    args = cli.parse_args()
    result, roles = replay(args.payload)
    if args.verify:
        require(result == read(HERE / "results.json"), "published result differs")
        print("Verified", result["requests"], "public requests; qualification", result["passes"])
    elif args.controller_env or args.worker_env:
        sys.stdout.buffer.write(export(result, roles, "controller" if args.controller_env else "worker"))
    else:
        sys.stdout.buffer.write(encode(result))
