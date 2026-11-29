"""Prepare the same-clock graph and edit-distance trial from the graph pilot package."""
import argparse
import json
from fractions import Fraction
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
GRAPH = HERE.parent / "gce-v13-paths-pilot"
EDIT = HERE.parent / "gce-v13-edit-distance"
sys.path.insert(0, str(GRAPH))
from prepare_pilot import read_archive, sha, write_guest
from shared_panel import ordinary

REGISTRY = "AONOHAKO_DURANTE_JUDGE_CASES"


def load(path):
    return json.loads(path.read_bytes())


def derive():
    spec = load(HERE / "protocol.json")
    source = GRAPH / "registration.json"
    if sha(source.read_bytes()) != spec["graph_registration_sha256"]:
        raise ValueError("different original graph registration")
    parent = load(source)
    if sha((GRAPH / "plan.json").read_bytes()) != parent["payload"]["plan.json"]:
        raise ValueError("different graph plan")
    graph = load(GRAPH / "plan.json")
    edit = runpy.run_path(str(EDIT / "prepare.py"))
    a, b = [edit["text"](n, seed, spec["alphabet"]) for n, seed in zip(spec["edit_lengths"], spec["seeds"], strict=True)]
    prior = load(HERE.parent / "gce-v13-edit-live" / "plan.json")
    h, w = spec["reference_dimensions"]
    original = prior["inputs"][str(h)]
    if list(map(len, original["stdin"].splitlines())) != [h, w] or not set(spec["reference_deadlines_ms"]) <= set(original["limits_ms"]):
        raise ValueError("unknown historical edit reference")
    area = Fraction(len(a) * len(b), h * w)
    limits = [round(ms * area) for ms in spec["reference_deadlines_ms"]]
    edit_key = str(len(a))
    inputs = {}
    problem_ids = {}
    groups = {}
    cells = []
    for key, limit in graph["protocol"]["nominees"].items():
        inputs[key] = dict(graph["inputs"][key], limits_ms=[limit])
        problem_ids[key] = graph["protocol"]["problem_id"]
        groups[key] = graph["protocol"]["solvers"]
    inputs[edit_key] = dict(stdin=f"{a}\n{b}\n", expected_stdout=f"{edit['bit_distance'](a, b)}\n", limits_ms=limits)
    problem_ids[edit_key] = spec["new_problem"]
    groups[edit_key] = spec["edit_solvers"]
    for key, data in inputs.items():
        fast = "block-myers" if key == edit_key else "radix"
        for ms in data["limits_ms"]:
            cells.extend([key, solver, ms, "correct"] for solver in groups[key])
            cells.append([key, fast, ms, "wrong"])
    first_graph = next(iter(graph["protocol"]["nominees"]))
    cells.extend([[first_graph, "radix", inputs[first_graph]["limits_ms"][0], "swapped-id"],
                  [edit_key, "block-myers", limits[-1], "swapped-id"]])
    proto = {k: graph["protocol"][k] for k in ("controller_commit", "controller_sha256", "nominal_wall_ms",
             "nominal_memory_mb", "output_bytes", "raw_limits", "arms", "repetitions", "wrong_expected_stdout", "problem_id")}
    proto["cells"] = cells
    plan = dict(protocol=proto, inputs=inputs, problem_ids=problem_ids, solvers=groups,
                models=graph["models"], runtime=graph["runtime"], runtime_options_id=graph["runtime_options_id"],
                protocol_sha256=sha((HERE / "protocol.json").read_bytes()),
                block_source_sha256=sha((HERE / "block_myers.cpp").read_bytes()), edit_flags=edit["FLAGS"])
    return plan, parent, graph


def exported(plan, public):
    role = "controller" if public else "worker"
    data = subprocess.check_output([sys.executable, "-B", str(GRAPH / "replay_pilot.py"), "--" + role + "-env"])
    env = json.loads(data)
    registry = json.loads(env[REGISTRY])
    graph_cases = registry["cases"]
    if len(graph_cases) != 2 or registry["schema"] != (2 if public else 1):
        raise ValueError("unexpected base graph scope")
    for key, item in plan["inputs"].items():
        if plan["problem_ids"][key] == plan["protocol"]["problem_id"]:
            continue
        for ms in item["limits_ms"]:
            graph_cases.append(dict(graph_cases[0], problem_id=plan["problem_ids"][key],
                                    stdin_sha256=sha(item["stdin"].encode()), time_ms=ms))
    env[REGISTRY] = json.dumps(registry)
    return (json.dumps(env, sort_keys=True, indent=2) + "\n").encode()


def build(graph_payload, destination, compiler):
    plan, parent, graph = derive()
    previous = read_archive(graph_payload, parent)
    files = {k: previous[k] for k in ("guest.py", "controller", "confirm_panel.py", "pilot_panel.py", "coin_panel.py", "panel.py")}
    before = b"from pilot_panel import environment_for, ordinary, schedule"
    if files["guest.py"].count(before) != 1:
        raise ValueError("unexpected graph guest import")
    files["guest.py"] = files["guest.py"].replace(before, before.replace(b"pilot_panel", b"shared_panel"))
    files["shared_panel.py"] = (HERE / "shared_panel.py").read_bytes()
    for solver in graph["binaries"]:
        files["bin/" + solver] = previous["bin/" + solver]
    historical = runpy.run_path(str(EDIT / "prepare.py"))
    known = dict(load(EDIT / "plan.json")["binaries"], **{"bit-vector": load(HERE.parent / "gce-v13-edit-live" / "plan.json")["binaries"]["bit-vector"]})
    edit_key = str(load(HERE / "protocol.json")["edit_lengths"][0])
    example = plan["inputs"][edit_key]
    with tempfile.TemporaryDirectory() as tmp:
        exe = Path(tmp) / "Main"
        for solver in plan["solvers"][edit_key]:
            if solver in historical["DEFINES"]:
                source, flags = EDIT / "edit.cpp", ["-D" + historical["DEFINES"][solver]]
            elif solver == "bit-vector":
                source, flags = HERE.parent / "gce-v13-edit-live/bit-vector.cpp", []
            else:
                source, flags = HERE / "block_myers.cpp", []
            subprocess.run([compiler, *historical["FLAGS"], *flags, source, "-o", exe], check=True)
            blob = exe.read_bytes()
            if solver in known and sha(blob) != known[solver]:
                raise ValueError(f"{solver}: does not match the original submitted binary")
            if subprocess.check_output([exe], input=example["stdin"].encode()) != example["expected_stdout"].encode():
                raise ValueError(f"{solver}: disagrees with the edit-distance oracle")
            files["bin/" + solver] = blob
    plan["binaries"] = {k[4:]: sha(blob) for k, blob in files.items() if k.startswith("bin/")}
    for role, public in (("controller", True), ("worker", False)):
        files[role + "-env.json"] = exported(plan, public)
    write_guest(HERE, destination, plan, files, parent, request_builder=ordinary)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("graph_payload", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--compiler", default="g++")
    args = parser.parse_args()
    build(args.graph_payload, args.destination, args.compiler)
