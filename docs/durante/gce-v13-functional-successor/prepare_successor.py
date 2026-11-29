"""Rebuild two successor fixtures and extend the installed seven-case role files."""
import argparse
import json
import runpy
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
PREVIOUS = HERE.parent / "gce-v13-shared-three-problems"
sys.path.insert(0, str(PREVIOUS))
from prepare_three import REGISTRY, derive as prior_plan, environment as prior_environment, load, sha
from prepare_pilot import encode, read_archive, registered_parent, write_guest
from three_panel import ordinary


def derive(binaries):
    spec = load(HERE / "protocol.json")
    parent, prior = registered_parent(spec["parent"], PREVIOUS.name)
    fixtures = runpy.run_path(str(HERE / "fixtures.py"))["cases"]()
    if list(fixtures) != spec["keys"] or any(v["limits_ms"] != spec["limits_ms"] for v in fixtures.values()):
        raise ValueError("different successor case order or deadlines")
    cells = []
    for key in spec["keys"]:
        for ms in spec["limits_ms"]:
            cells.extend([key, solver, ms, "correct"] for solver in spec["solver_names"])
            cells.append([key, "binary_lifting", ms, "wrong"])
    for key, ms, fast, slow, _ in spec["legacy_controls"]:
        cells.extend([[key, fast, ms, "correct"], [key, fast, ms, "wrong"], [key, slow, ms, "correct"]])
    cells.extend(spec["routing_controls"])
    plan = dict(prior, protocol=dict(prior["protocol"], cells=cells),
                problem_ids=dict(prior["problem_ids"], **{k: spec["problem"] for k in fixtures}),
                inputs=dict(prior["inputs"], **fixtures),
                control_problem_ids=dict(prior["control_problem_ids"], **{"swap-successor": spec["problem"]}),
                solvers=dict(prior["solvers"], **{k: spec["solver_names"] for k in fixtures}),
                binaries=dict(prior["binaries"], **binaries), protocol_sha256=sha((HERE / "protocol.json").read_bytes()))
    if (set(binaries) != set(spec["solver_names"]) or len(cells) != 56 or
            len({tuple(c) for c in cells}) != len(cells) or plan["models"]["candidate"]["price"] != "444139/1000000"):
        raise ValueError("different submissions, clock or public request schedule")
    plan["sources"] = {f.name: sha(f.read_bytes()) for f in [HERE / "fixtures.py", HERE / "solvers/common.hpp",
                       *(HERE / "solvers" / (n + ".cpp") for n in spec["solver_names"])]}
    return plan, parent


def case_index(plan):
    return {key: dict(problem_id=plan["problem_ids"][key], limits_ms=v["limits_ms"],
                      stdin_sha256=sha(v["stdin"].encode()), stdin_bytes=len(v["stdin"].encode()),
                      stdout_sha256=sha(v["expected_stdout"].encode()), stdout_bytes=len(v["expected_stdout"].encode()))
            for key, v in plan["inputs"].items()}


def environment(plan, parent, public):
    previous, source, _ = prior_plan()
    data = prior_environment(previous, source, public)
    role = "controller" if public else "worker"
    if sha(data) != parent["payload"][role + "-env.json"]:
        raise ValueError("different original seven-case role file")
    env = json.loads(data)
    registry = json.loads(env[REGISTRY])
    for key in load(HERE / "protocol.json")["keys"]:
        item = plan["inputs"][key]
        for ms in item["limits_ms"]:
            registry["cases"].append(dict(registry["cases"][0], problem_id=plan["problem_ids"][key],
                                          stdin_sha256=sha(item["stdin"].encode()), time_ms=ms))
    env[REGISTRY] = json.dumps(registry)
    return (json.dumps(env, sort_keys=True, indent=2) + "\n").encode()


def build(parent_payload, destination, compiler):
    spec = load(HERE / "protocol.json")
    with tempfile.TemporaryDirectory() as tmp:
        staging = Path(tmp)
        compiled = {}
        for name in spec["solver_names"]:
            output = staging / name
            subprocess.run([compiler, *spec["flags"], HERE / "solvers" / (name + ".cpp"), "-o", output], check=True)
            compiled["bin/" + name] = output.read_bytes()
        plan, parent = derive({k[4:]: sha(v) for k, v in compiled.items()})
        files = read_archive(parent_payload, parent)
        files.update(compiled)
        for role in ("controller", "worker"):
            files[role + "-env.json"] = environment(plan, parent, role == "controller")
        write_guest(staging, destination, plan, files, parent, request_builder=ordinary)
        (HERE / "registration.json").write_bytes((staging / "registration.json").read_bytes())
        (HERE / "cases.json").write_bytes(encode(case_index(plan)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("parent_payload", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--compiler", default="g++")
    args = parser.parse_args()
    build(args.parent_payload, args.destination, args.compiler)
