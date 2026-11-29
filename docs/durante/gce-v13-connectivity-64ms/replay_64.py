"""Verify the registered 64 ms public routes and independently scoped clock measurements."""
import json
import tarfile

from prepare_64 import HERE, PRIOR, case_index, derive, encode, load, ordinary, roles, sha
import reprice
from replay_dc import replay as discovery_replay
from replay_pilot import AC, PHASES, check_registration, collect, require
from replay_shared import main, resource_cost
from score_dc import receipt as discovery_receipt, score_routes
from transfer_panel import endpoint_arm

FREEZE = "76f08020863c50a09e3728915db7c3b656a3445d"
REGISTRATION = "ee79add3d5c3b8a078a96458b4ddfa290a756f7eca7e7d65f4994155440cdb80"


def verify_endpoint(row):
    require(row["endpoint"] == endpoint_arm(row["arm"], row["cell"]), "different public service pair")


def receipt(plan, cell, arm, response, stdout, events, *, allow_timeout_prefix):
    row = discovery_receipt(plan, cell, arm, response, stdout, events, allow_timeout_prefix=allow_timeout_prefix)
    if cell[-1] == "full-clock":
        if arm == "candidate":
            require(row["route"] in ("direct", "confirmed") and
                    (row["route"] != "direct" or row["verdict"] == AC), "unmeasured research request or bad answer")
            row["work_units"] = reprice.work_units(response)
        else:
            require(row["route"] == "native" and row["verdict"] == AC, "missing independent ample native completion")
    return row


def score(plan, pairs):
    nominal = {k: v for k, v in pairs.items() if k[-1] != "full-clock"}
    qualification = score_routes(plan, nominal)
    ample = [k for k in nominal if k[-2:] == (plan["diagnostic_ms"], "off-limit")]
    require(len(ample) == len(plan["dc_keys"]) * len(PHASES) * plan["protocol"]["repetitions"],
            "missing ample request on the release candidate")
    for k in ample:
        if any(v["route"] != "native" or v["verdict"] != AC for v in nominal[k].values()):
            qualification["controls"].append([*k, "ample request on release services must use native AC"])
            qualification["passes"] = False
    diagnostics = {b: resource_cost([v for k, v in pairs.items() if k[0] == b and k[-1] == "full-clock"]) for b in PHASES}
    return dict(qualification, diagnostics=diagnostics, timing_accuracy=reprice.evaluate(plan, pairs),
                all_boots={b: resource_cost([v for k, v in pairs.items() if k[0] == b]) for b in PHASES})


def replay(payload=None):
    frozen = load(HERE / "registration.json")
    names = load(HERE / "protocol.json")["new_solvers"]
    plan, parent = derive({k: frozen["payload"]["bin/" + k] for k in names})
    _, reg = check_registration(HERE, REGISTRATION, payload, plan, parent, request_builder=ordinary, generated_plan=encode(plan))
    files = reg["payload"]
    additions = {"transfer_panel.py", "diagnostic-controller-env.json", "diagnostic-worker-env.json", *("bin/" + k for k in names)}
    require(set(files) == set(parent["payload"]) | additions and
            {k for k, v in parent["payload"].items() if files[k] != v} == {"guest.py", "plan.json", "controller-env.json", "worker-env.json"}
            and sha((HERE / "transfer_panel.py").read_bytes()) == files["transfer_panel.py"], "different overlay contents")
    previous, _ = discovery_replay()
    require(previous == load(PRIOR / "results.json") and previous["previous_passes"] and not previous["passes"],
            "different ten-entry qualification or discovery result")
    actual_roles = roles(plan)
    require(all(sha(raw) == files[n] for n, raw in actual_roles.items()) and case_index(plan) == load(HERE / "cases.json"),
            "different installed nominal or research scopes")
    for boot in PHASES:
        with tarfile.open(HERE / "evidence" / (boot + ".tar.gz")) as src:
            for row in map(json.loads, src.extractfile("output/trials.jsonl")):
                verify_endpoint(row)
    pairs = collect(plan, reg, folder=HERE, previous=PRIOR, freeze=FREEZE, allow_timeout_prefix=True, receipt_verifier=receipt)
    current = score(plan, pairs)
    return dict(current, previous_ten_pass=previous["previous_passes"], discovery_joint_pass=previous["passes"]), {
        role: actual_roles[role + "-env.json"] for role in ("controller", "worker")}


if __name__ == "__main__":
    main(HERE, replay)
