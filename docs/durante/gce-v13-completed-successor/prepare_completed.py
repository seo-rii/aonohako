"""Register a scoped completed-CPU confirmation experiment on the ordinary judging API."""
import argparse
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
PREVIOUS = HERE.parent / "gce-v13-functional-successor"
sys.path.append(str(PREVIOUS))
from prepare_successor import REGISTRY, case_index, derive as previous_plan, encode, load, sha
from prepare_three import derive as seven_plan, environment as seven_role
from prepare_pilot import read_archive, write_guest
from three_panel import ordinary


def derive(rolling):
    spec = load(HERE / "protocol.json")
    parent = load(PREVIOUS / "registration.json")
    previous_spec = load(PREVIOUS / "protocol.json")
    definitions = previous_spec["solver_names"]
    before, _ = previous_plan({k: parent["payload"]["bin/" + k] for k in definitions})
    if (sha((PREVIOUS / "registration.json").read_bytes()) != spec["parent_registration"] or
            sha(encode(before)) != parent["payload"]["plan.json"]):
        raise ValueError("different failed successor study")
    original, _, _ = seven_plan()
    fixture = runpy.run_path(str(HERE / "fixtures.py"))["cases"]()
    new_keys = [*spec["discovery"], spec["holdout"]]
    if set(fixture) != {spec["holdout"]} or spec["solvers"] != [*definitions, "rolling"]:
        raise ValueError("unexpected holdout or contestants")
    inputs = dict(original["inputs"])
    for key in new_keys:
        inputs[key] = dict((fixture if key == spec["holdout"] else before["inputs"])[key], limits_ms=[96])
    if len({sha(inputs[k]["stdin"].encode()) for k in new_keys}) != 3:
        raise ValueError("successor fixtures must be distinct")
    cells = []
    for key in new_keys:
        cells.extend([key, solver, 96, "correct"] for solver in spec["solvers"])
        cells.append([key, "block_jumps", 96, "wrong"])
    for key, ms, fast, slow, _ in previous_spec["legacy_controls"]:
        cells.extend([[key, fast, ms, "correct"], [key, fast, ms, "wrong"], [key, slow, ms, "correct"]])
    excluded = [[key, "block_jumps", ms, "off-limit"] for key in new_keys for ms in (24, 48)]
    excluded.extend([key, "pointer", 1000, "off-limit"] for key in new_keys)
    excluded.extend([key, "block_jumps", 96, "unregistered"] for key in new_keys)
    excluded.extend([["linear", "block_jumps", 96, "swap-graph"], ["20011", "radix", 22, "swap-successor"],
                     ["20011", "radix", 22, "swap-coins"]])
    cells.extend(excluded)
    controller = load(HERE / "controller.json")
    plan = dict(before, protocol=dict(before["protocol"], cells=cells, arms=spec["arms"],
                                     controller_commit=controller["commit"], controller_sha256=controller["sha256"]),
                inputs=inputs, problem_ids=dict(before["problem_ids"], **{spec["holdout"]: spec["problem"]}),
                models={"baseline": before["models"]["candidate"], "candidate": before["models"]["candidate"]},
                solvers=dict(original["solvers"], **{k: spec["solvers"] for k in new_keys}),
                binaries=dict(before["binaries"], rolling=rolling), excluded=excluded,
                retained=previous_spec["legacy_controls"], successor_keys=new_keys,
                protocol_sha256=sha((HERE / "protocol.json").read_bytes()),
                sources={key: sha((HERE / key).read_bytes()) for key in ("fixtures.py", "rolling.cpp", "controller.json")})
    if len(cells) != 54 or len({tuple(c) for c in cells}) != 54:
        raise ValueError("unexpected three-arm schedule")
    return plan, parent


def environment(plan, public, corrected):
    original, parent, _ = seven_plan()
    previous = seven_role(original, parent, public)
    old_reg = load(PREVIOUS.parent / "gce-v13-shared-three-problems/registration.json")
    name = "controller-env.json" if public else "worker-env.json"
    if sha(previous) != old_reg["payload"][name]:
        raise ValueError("different original seven-case roles")
    env = json.loads(previous)
    registry = json.loads(env[REGISTRY])
    for key in plan["successor_keys"]:
        entry = dict(registry["cases"][0], problem_id=plan["problem_ids"][key],
                     stdin_sha256=sha(plan["inputs"][key]["stdin"].encode()), time_ms=96)
        if public and corrected:
            entry["confirm_completed_cpu"] = True
        registry["cases"].append(entry)
    env[REGISTRY] = json.dumps(registry)
    return (json.dumps(env, sort_keys=True, indent=2) + "\n").encode()


def build(parent_payload, controller, output, compiler):
    spec = load(PREVIOUS / "protocol.json")
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        exe = folder / "rolling"
        subprocess.run([compiler, *spec["flags"], HERE / "rolling.cpp", "-o", exe], check=True)
        rolling = exe.read_bytes()
        plan, parent = derive(sha(rolling))
        files = read_archive(parent_payload, parent)
        files.update({"bin/rolling": rolling, "controller": controller.read_bytes()})
        if sha(files["controller"]) != plan["protocol"]["controller_sha256"]:
            raise ValueError("controller binary differs from the frozen build")
        before = b"from three_panel import environment_for, ordinary, schedule"
        if files["guest.py"].count(before) != 1:
            raise ValueError("different ordinary guest")
        files["guest.py"] = files["guest.py"].replace(before, before.replace(b"three_panel", b"completed_panel"))
        files["completed_panel.py"] = (HERE / "completed_panel.py").read_bytes()
        files["worker-env.json"] = environment(plan, False, True)
        files["controller-env.json"] = environment(plan, True, True)
        files["baseline-controller-env.json"] = environment(plan, True, False)
        write_guest(folder, output, plan, files, parent, request_builder=ordinary)
        (HERE / "registration.json").write_bytes((folder / "registration.json").read_bytes())
        (HERE / "cases.json").write_bytes(encode(case_index(plan)))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for key in ("parent_payload", "controller", "output"):
        cli.add_argument(key, type=Path)
    cli.add_argument("--compiler", default="g++")
    args = cli.parse_args()
    build(args.parent_payload, args.controller, args.output, args.compiler)
