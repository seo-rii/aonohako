"""Register deterministic inputs, submission artifacts, roles and ordinary request bodies."""
import argparse
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
PRIOR = HERE.parent / "gce-v13-integrated-successor"
sys.path.insert(0, str(PRIOR))
from prepare_integrated import derive as integrated_plan
from prepare_completed import environment as successor_environment
from prepare_successor import REGISTRY, case_index, encode, load, sha
from prepare_pilot import read_archive, write_guest
from dc_panel import ordinary


def derive(binaries):
    spec = load(HERE / "protocol.json")
    before, _ = integrated_plan()
    parent = load(PRIOR / "registration.json")
    if sha((PRIOR / "registration.json").read_bytes()) != spec["parent_registration"] or sha(encode(before)) != parent["payload"]["plan.json"]:
        raise ValueError("different integrated controller or previous judging plan")
    fixtures = runpy.run_path(str(HERE / "fixtures.py"))["fixtures"]()
    keys, solvers = spec["keys"], spec["solvers"]
    if set(fixtures) != set(keys) or set(binaries) != {*solvers, "pointer_off_by_one"} or set(keys) & before["inputs"].keys():
        raise ValueError("different candidate inputs or submissions")
    inputs = {k: dict(fixtures[k], limits_ms=spec["limits_ms"]) for k in keys}
    if len({item["stdin"] for item in inputs.values()}) != len(keys):
        raise ValueError("duplicate candidate input")
    cells = []
    for key in keys:
        for ms in spec["limits_ms"]:
            cells.extend([key, name, ms, "correct"] for name in solvers)
            cells.append([key, "rollback", ms, "wrong"])
    for key, ms, fast, slow, _ in before["retained"]:
        cells.extend([[key, fast, ms, "correct"], [key, fast, ms, "wrong"], [key, slow, ms, "correct"]])
    for key in before["successor_keys"]:
        cells.extend([[key, "block_jumps", 96, "correct"], [key, "block_jumps", 96, "wrong"],
                      [key, "pointer_off_by_one", 96, "wrong-submission"],
                      [key, "pointer_off_by_one", 1000, "wrong-submission"]])
    excluded = []
    for key in keys:
        excluded.extend([[key, "rollback", 96, "off-limit"], [key, "rollback", 64, "unregistered"]])
        excluded.extend([key, name, 1000, "off-limit"] for name in solvers)
    excluded.extend([[keys[0], "rollback", 64, "swap-successor"], ["linear", "block_jumps", 96, "swap-connectivity"]])
    cells.extend(excluded)
    sources = [HERE / "fixtures.py", HERE / "dc_panel.py", *sorted((HERE / "solvers").glob("*.hpp")),
               *(HERE / "solvers" / (name + ".cpp") for name in binaries)]
    plan = dict(before, inputs={**before["inputs"], **inputs},
                problem_ids={**before["problem_ids"], **{k: spec["problem"] for k in keys}},
                control_problem_ids={**before["control_problem_ids"], "swap-connectivity": spec["problem"]},
                solvers={**before["solvers"], **{k: solvers for k in keys}}, binaries={**before["binaries"], **binaries},
                dc_keys=keys, dc_solvers=solvers, excluded=excluded,
                models={"candidate": before["models"]["candidate"]},
                protocol=dict(before["protocol"], arms=["native", "candidate"], cells=cells),
                protocol_sha256=sha((HERE / "protocol.json").read_bytes()),
                sources={str(p.relative_to(HERE)): sha(p.read_bytes()) for p in sources})
    shared = HERE.parent / "gce-v13-functional-successor/solvers/common.hpp"
    plan["sources"]["../gce-v13-functional-successor/solvers/common.hpp"] = sha(shared.read_bytes())
    if len(set(map(tuple, cells))) != len(cells):
        raise ValueError("duplicate request cell")
    return plan, parent


def environment(plan, public):
    old_plan, _ = integrated_plan()
    parent = load(PRIOR / "registration.json")
    previous = successor_environment(old_plan, public, True)
    role = "controller" if public else "worker"
    if sha(previous) != parent["payload"][role + "-env.json"]:
        raise ValueError("different starting registry")
    env = json.loads(previous)
    book = json.loads(env[REGISTRY])
    for key in plan["dc_keys"]:
        case = plan["inputs"][key]
        for ms in case["limits_ms"]:
            entry = dict(book["cases"][0], problem_id=plan["problem_ids"][key],
                         stdin_sha256=sha(case["stdin"].encode()), time_ms=ms)
            if public:
                entry["confirm_completed_cpu"] = True
            book["cases"].append(entry)
    env[REGISTRY] = json.dumps(book)
    return (json.dumps(env, sort_keys=True, indent=2) + "\n").encode()


def build(previous, output, compiler):
    spec = load(HERE / "protocol.json")
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        compiled = {}
        for name in [*spec["solvers"], "pointer_off_by_one"]:
            dest = folder / name
            subprocess.run([compiler, *spec["flags"], HERE / "solvers" / (name + ".cpp"), "-o", dest], check=True)
            compiled[name] = dest.read_bytes()
        plan, parent = derive({k: sha(v) for k, v in compiled.items()})
        files = read_archive(previous, parent)
        files.update({"bin/" + k: v for k, v in compiled.items()})
        old_import = b"from completed_panel import environment_for, ordinary, schedule"
        if files["guest.py"].count(old_import) != 1:
            raise ValueError("different installed public guest")
        files["guest.py"] = files["guest.py"].replace(old_import, old_import.replace(b"completed_panel", b"dc_panel"))
        files["dc_panel.py"] = (HERE / "dc_panel.py").read_bytes()
        for role in ("controller", "worker"):
            files[role + "-env.json"] = environment(plan, role == "controller")
        write_guest(folder, output, plan, files, parent, request_builder=ordinary)
        (HERE / "registration.json").write_bytes((folder / "registration.json").read_bytes())
        (HERE / "cases.json").write_bytes(encode(case_index(plan)))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("previous", type=Path)
    cli.add_argument("destination", type=Path)
    cli.add_argument("--compiler", default="g++")
    args = cli.parse_args()
    build(args.previous, args.destination, args.compiler)
