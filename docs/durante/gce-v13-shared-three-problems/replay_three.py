"""Replay the seven-case study and export the registered controller and worker settings."""
import json

from prepare_three import COINS, HERE, SHARED, derive, environment, load, ordinary, sha
from replay_pilot import check_registration, collect, require
from replay_shared import main, verify_scope
from score import score

FREEZE = "827587a5ec4186dae1092b3d8847f67f68ec307a"
REGISTRATION = "0199b4e5fe19d18258383863a1b14630876464d9c72ab8d910fa9bb52077e962"


def verified_panel(payload=None):
    plan, parent, coin = derive()
    _, reg = check_registration(HERE, REGISTRATION, payload, plan, parent, request_builder=ordinary)
    files = reg["payload"]
    for name, digest in parent["payload"].items():
        if name not in ("guest.py", "controller-env.json", "worker-env.json", "plan.json"):
            require(files[name] == digest, "different graph/edit guest or contestants")
    require(all(files["bin/" + name] == digest for name, digest in plan["binaries"].items()) and
            all(files[name] == digest for name, digest in coin["payload"].items() if name.startswith("bin/"))
            and sha((HERE / "three_panel.py").read_bytes()) == files["three_panel.py"],
            "different submissions or ordinary requests")
    roles = {}
    for role in ("controller", "worker"):
        public = role == "controller"
        data = environment(plan, parent, public)
        require(sha(data) == files[role + "-env.json"], "different guest role settings")
        verify_scope(plan, json.loads(data), public)
        roles[role] = data
    pairs = collect(plan, reg, folder=HERE, previous=SHARED, freeze=FREEZE)
    hosts = load(HERE / "evidence/infrastructure.json").values()
    for prior in (COINS, HERE.parent / "gce-v13-shared-clock-cost"):
        history = load(prior / "evidence/infrastructure.json").values()
        for key in ("instance_id", "boot_disk_id", "boot_sha256"):
            require({guest[key] for guest in hosts}.isdisjoint(guest[key] for guest in history),
                    "reused an earlier study's instance, boot disk or boot")
    return plan, reg, pairs, roles


def replay(payload=None):
    plan, _, pairs, roles = verified_panel(payload)
    return score(plan, pairs), roles


if __name__ == "__main__":
    main(folder=HERE, study_replay=replay)
