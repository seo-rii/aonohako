"""Verify the three live arms and release alternative settings only after all gates pass."""
import argparse
import json
from pathlib import Path
import sys

from prepare_cost import HERE, SHARED, derive, ordinary, repriced_environment, sha
from prepare_shared import exported, load
from replay_pilot import check_registration, collect, require
from replay_shared import verify_scope
from score_cost import score

FREEZE = "01ceea525fc6a475908c9182cad5d535632deec1"
REGISTRATION = "e79dc60a1e69d73d6ebaeb6148713eaf217b05ebb80f63aa7111575a031b20dc"


def replay(payload=None):
    plan, parent, previous = derive()
    _, reg = check_registration(HERE, REGISTRATION, payload, plan, parent, request_builder=ordinary)
    require(reg["request_sha256"] == parent["request_sha256"] and
            reg["payload"]["cost_panel.py"] == sha((HERE / "cost_panel.py").read_bytes()) and
            all(reg["payload"][name] == digest for name, digest in parent["payload"].items()
                if name not in ("guest.py", "plan.json")), "different request bytes, binaries or original harness")
    environments = {}
    for role in ("controller", "worker"):
        public = role == "controller"
        baseline = exported(previous, public)
        key = role + "-env.json"
        require(sha(baseline) == reg["payload"][key], "baseline configuration identity")
        verify_scope(previous, json.loads(baseline), public)
        env = repriced_environment(baseline, plan)
        verify_scope(plan, json.loads(env), public)
        require(sha(env) == reg["payload"]["candidate-" + key], "candidate configuration identity")
        environments[role] = env
    triples = collect(plan, reg, folder=HERE, previous=SHARED, freeze=FREEZE)
    return score(plan, triples), environments


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--payload", type=Path)
    actions = parser.add_mutually_exclusive_group()
    for name in ("verify", "controller-env", "worker-env"):
        actions.add_argument("--" + name, action="store_true")
    args = parser.parse_args()
    result, roles = replay(args.payload)
    if args.verify or args.controller_env or args.worker_env:
        require(result == load(HERE / "results.json"), "published result differs from verified receipts")
    if args.controller_env or args.worker_env:
        require(result["passes"], "the alternative clock failed its preregistered release gate")
        sys.stdout.buffer.write(roles["controller" if args.controller_env else "worker"])
    elif args.verify:
        print(f"Verified 666 public calls and all prespecified gates. Alternative settings eligible: {result['passes']}.")
    else:
        print(json.dumps(result, indent=2))
