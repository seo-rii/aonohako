"""Replay the three public arms and publish the exact corrected settings on joint success."""
import argparse
import json
from pathlib import Path
import sys

from prepare_completed import HERE, PREVIOUS, REGISTRY, case_index, derive, encode, environment, load, ordinary, sha
from replay_pilot import check_registration, collect, require
from replay_shared import verify_scope
from score_completed import receipt, score

FREEZE = "96028da8e0b8a8acebedcf672b353519885c6569"
REGISTRATION = "184c5f213e005bc933373da46a1a96fb338c95f05d5c5e6bab9cfde2901248cf"


def scope(plan, raw, public, corrected):
    env = json.loads(raw)
    book = json.loads(env[REGISTRY])
    marked = []
    for entry in book["cases"]:
        if "confirm_completed_cpu" in entry:
            require(entry.pop("confirm_completed_cpu") is True, "wrong completed CPU flag")
            marked.append((entry["problem_id"], entry["stdin_sha256"], entry["time_ms"]))
    want = [(plan["problem_ids"][k], sha(plan["inputs"][k]["stdin"].encode()), 96) for k in plan["successor_keys"]]
    require(sorted(marked) == sorted(want if public and corrected else []), "unexpected completed CPU scope")
    env[REGISTRY] = json.dumps(book)
    verify_scope(plan, env, public)


def replay(payload=None):
    reg = load(HERE / "registration.json")
    plan, parent = derive(reg["payload"]["bin/rolling"])
    check_registration(HERE, REGISTRATION, payload, plan, parent, request_builder=ordinary, generated_plan=encode(plan))
    require(case_index(plan) == load(HERE / "cases.json") and
            sha((HERE / "completed_panel.py").read_bytes()) == reg["payload"]["completed_panel.py"],
            "different public harness or fingerprinted cases")
    for name, digest in parent["payload"].items():
        if name not in ("controller", "guest.py", "plan.json", "controller-env.json", "worker-env.json"):
            require(reg["payload"][name] == digest, "different parent binary or worker harness")
    roles = {}
    for role, corrected in (("controller", False), ("controller", True), ("worker", True)):
        public = role == "controller"
        raw = environment(plan, public, corrected)
        name = ("" if corrected else "baseline-") + role + "-env.json"
        require(sha(raw) == reg["payload"][name], "different installed environment")
        scope(plan, raw, public, corrected)
        if corrected:
            roles[role] = raw
    triples = collect(plan, reg, folder=HERE, previous=PREVIOUS, freeze=FREEZE,
                      allow_timeout_prefix=True, receipt_verifier=receipt)
    return score(plan, triples), roles


def main(folder=HERE, study_replay=replay, label="completed CPU configuration"):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--payload", type=Path)
    mode = cli.add_mutually_exclusive_group()
    for option in ("verify", "controller-env", "worker-env"):
        mode.add_argument("--" + option, action="store_true")
    args = cli.parse_args()
    result, roles = study_replay(args.payload)
    if args.verify or args.controller_env or args.worker_env:
        require(result == load(folder / "results.json"), "published results differ from verified receipts")
    if args.controller_env or args.worker_env:
        require(result["passes"], "completed CPU configuration failed its preregistered gate")
        sys.stdout.buffer.write(roles["controller" if args.controller_env else "worker"])
    elif args.verify:
        print(f"Verified 972 public requests; {label} passed: {result['passes']}.")
    else:
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
