"""Verify public receipts and release the tested roles only after joint qualification."""
import json

from counter_summary import counters
from prepare_successor import HERE, PREVIOUS, case_index, derive, encode, environment, load, ordinary, sha
from replay_pilot import check_registration, collect, require
from replay_shared import main, verify_scope
from score_successor import layout_comparison, score

FREEZE = "006c5521604ed97d8402991393af33680ed75cad"
REGISTRATION = "51d4b762ac3587367c687334726bfcde8998109115325abc365e52a54a9de919"


def replay(payload=None):
    spec = load(HERE / "protocol.json")
    registration = load(HERE / "registration.json")
    built = {k: registration["payload"]["bin/" + k] for k in spec["solver_names"]}
    plan, parent = derive(built)
    _, reg = check_registration(HERE, REGISTRATION, payload, plan, parent, request_builder=ordinary,
                                generated_plan=encode(plan))
    require(case_index(plan) == load(HERE / "cases.json"), "different published cases or oracle")
    for name, digest in parent["payload"].items():
        if name not in ("plan.json", "controller-env.json", "worker-env.json"):
            require(reg["payload"][name] == digest, "different parent executable or HTTP harness")
    roles = {}
    for role in ("controller", "worker"):
        public = role == "controller"
        raw = environment(plan, parent, public)
        require(sha(raw) == reg["payload"][role + "-env.json"], "different installed role file")
        verify_scope(plan, json.loads(raw), public)
        roles[role] = raw
    pairs = collect(plan, reg, folder=HERE, previous=PREVIOUS, freeze=FREEZE, allow_timeout_prefix=True)
    result = score(plan, pairs)
    result["counter_observations"] = counters()
    result["layout_comparison_96ms"] = layout_comparison(spec["solver_names"], pairs, result["counter_observations"])
    return result, roles


if __name__ == "__main__":
    main(folder=HERE, study_replay=replay)
