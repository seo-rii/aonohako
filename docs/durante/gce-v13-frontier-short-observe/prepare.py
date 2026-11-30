"""Create ordinary HTTP requests for the registered static BFS executable and twelve held-out inputs."""
import argparse
import json
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / "gce-v13-coin-observe-transfer"
sys.path.insert(0, str(BASE))
from prepare_observe import encode, read_archive, sha, write_guest
from observe_panel import request
from replay_observe import registration as base_registration, require


def protocol():
    raw = (HERE / "protocol.json").read_bytes()
    require(sha(raw) == "504ea0e1cdba462af9b5bf9ae360d485df7b835d1c225eb6667cf9d952d2f651",
            "public forecasts differ from the preregistration")
    return json.loads(raw)


def plan():
    return public_plan(protocol())


def public_plan(spec, *, expected_count=12):
    prior, reg = base_registration(None)
    cells = spec["cases"]
    require(len(cells) == expected_count and spec["elf_sha256"] == prior["binaries"]["frontier"], "different holdouts or solver")
    for case in cells.values():
        require(sha(case["stdin"].encode()) == case["input_sha256"] and
                sha(case["expected_stdout"].encode()) == case["stdout_sha256"] and
                int(case["stdin"].split()[0]) == case["target"], "input, target or oracle mismatch")
    p = {k:prior[k] for k in ("durante_freeze", "runtime", "controller_sha256", "nominal_limits", "resource_limits",
                              "fitted", "public", "arms", "repetitions")}
    p.update(binaries={"frontier":spec["elf_sha256"]}, solvers=["frontier"], cases=cells,
             protocol=dict(arms=p["arms"], repetitions=p["repetitions"], cells=[[c,"frontier"] for c in cells]))
    return p, reg


def build(controller, solver, destination):
    return build_overlay(*plan(), controller, solver, destination)


def build_overlay(p, parent, controller, solver, destination):
    blobs = {"controller":controller.read_bytes(), "bin/frontier":solver.read_bytes()}
    for filename in ("observe_panel.py", "guest.py"):
        blobs[filename] = (BASE / filename).read_bytes()
    require(all(sha(v) == parent["payload"][k] for k,v in blobs.items()), "unregistered public program or harness")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        write_guest(root, destination, p, blobs, parent, request_builder=request)
        return (root / "registration.json").read_bytes()


def build_cli(folder, load_plan, description):
    cli = argparse.ArgumentParser(description=description)
    for name in ("controller", "solver", "destination"):
        cli.add_argument(name, type=Path)
    args = cli.parse_args()
    reg = build_overlay(*load_plan(), args.controller, args.solver, args.destination)
    path = folder / "registration.json"
    if path.exists():
        require(path.read_bytes() == reg, "payload differs from registration")
    else:
        path.write_bytes(reg)


if __name__ == "__main__":
    build_cli(HERE, plan, __doc__)
