"""Verify the old and new boot pairs before releasing the integrated controller's roles."""
from prepare_integrated import HERE, PRIOR, derive, encode, load, ordinary, sha
from replay_completed import main, replay as previous_replay
from replay_pilot import check_registration, collect, require
from score_completed import receipt, score

FREEZE = "ce8aa846284db1f495394edbfaebe19b9e6df022"
REGISTRATION = "c2af225b49e9091b6874b28e2c030b07918208d0645201b20e8f0bdc7d41cee5"


def joint(previous, current):
    return dict(passes=previous["passes"] and current["passes"],
                previous_passes=previous["passes"], integrated=current)


def replay(payload=None):
    plan, parent = derive()
    _, reg = check_registration(HERE, REGISTRATION, payload, plan, parent, request_builder=ordinary,
                                generated_plan=encode(plan))
    require(reg["request_sha256"] == parent["request_sha256"] and reg["expected_rows"] == parent["expected_rows"] and
            set(reg["payload"]) == set(parent["payload"]) and
            {k for k in reg["payload"] if reg["payload"][k] != parent["payload"][k]} == {"controller", "plan.json"},
            "a request, worker, role, contestant or guest differs from the registered earlier study")
    previous, roles = previous_replay()
    require(previous == load(PRIOR / "results.json"), "different prior gate or evidence")
    require(all(sha(blob) == reg["payload"][role + "-env.json"] for role,blob in roles.items()),
            "different roles installed on the integrated guests")
    triples = collect(plan, reg, folder=HERE, previous=PRIOR, freeze=FREEZE, allow_timeout_prefix=True,
                      receipt_verifier=receipt)
    return joint(previous, score(plan, triples)), roles


if __name__ == "__main__":
    main(HERE, replay, "integrated controller, including the two earlier boots")
