"""Reproduce the registered public experiment and publish its roles only on joint success."""
from prepare_dc import HERE, PRIOR, case_index, derive, encode, environment, load, ordinary, sha
from replay_pilot import check_registration, collect, require
from replay_integrated import replay as previous_replay
from replay_shared import main
from score_dc import receipt, score

FREEZE = "755fcc453b77ff6e12042b6582c41c3b6ad165e1"
REGISTRATION = "bbb722b2210034532ff463e6b31ad41ae08ca65784660220f3851244a45f0374"


def replay(payload=None):
    frozen = load(HERE / "registration.json")
    spec = load(HERE / "protocol.json")
    solvers = [*spec["solvers"], "pointer_off_by_one"]
    plan, parent = derive({k: frozen["payload"]["bin/" + k] for k in solvers})
    _, reg = check_registration(HERE, REGISTRATION, payload, plan, parent, request_builder=ordinary, generated_plan=encode(plan))
    held = set(reg["payload"]) - {"dc_panel.py", *("bin/" + k for k in solvers)}
    require(held == set(parent["payload"]) and
            {k for k in held if reg["payload"][k] != parent["payload"][k]}
            == {"controller-env.json", "worker-env.json", "guest.py", "plan.json"}
            and sha((HERE / "dc_panel.py").read_bytes()) == reg["payload"]["dc_panel.py"],
            "different controller, inherited submissions, public guest or roles")
    previous, _ = previous_replay()
    require(previous == load(PRIOR / "results.json"), "prior integrated qualification changed")
    roles = {role: environment(plan, role == "controller") for role in ("controller", "worker")}
    require(all(sha(raw) == reg["payload"][role + "-env.json"] for role, raw in roles.items()),
            "different installed registry")
    require(load(HERE / "cases.json") == case_index(plan), "different case identities")
    pairs = collect(plan, reg, folder=HERE, previous=PRIOR, freeze=FREEZE, allow_timeout_prefix=True,
                    receipt_verifier=receipt)
    current = score(plan, pairs)
    result = dict(current, previous_passes=previous["passes"], passes=previous["passes"] and current["passes"],
                  all_boots={boot: groups["all"] for boot, groups in current["boots"].items()})
    return result, roles


if __name__ == "__main__":
    main(HERE, replay)
