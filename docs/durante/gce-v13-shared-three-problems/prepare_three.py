"""Combine previously registered contestant submissions and qualify one common upper clock."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys
import tarfile

HERE = Path(__file__).resolve().parent
SHARED = HERE.parent / "gce-v13-shared-graph-edit"
COINS = HERE.parent / "gce-v13-coin-pilot"
sys.path.insert(0, str(SHARED))
from prepare_shared import REGISTRY, exported as shared_environment, load, sha
from prepare_pilot import read_archive, registered_parent, write_guest
from three_panel import ordinary


def historical_coverage(journals, coin):
    forecast = {}
    for phase, digest in journals.items():
        path = COINS / "evidence" / (phase + ".tar.gz")
        if sha(path.read_bytes()) != digest:
            raise ValueError("different historical coin observations")
        counts = Counter()
        with tarfile.open(path) as archive:
            for row in map(json.loads, archive.extractfile("output/trials.jsonl")):
                key, solver, ms, mode = row["cell"]
                result = row["result"]
                if (row["arm"] != "candidate" or mode not in ("wrong", "correct") or
                        ms != coin["protocol"]["nominees"][key] or "work_measurement_judgment" not in result):
                    continue
                measured = result["work_measurement"]
                if not measured["complete"] or measured["quality"] != "uninterrupted":
                    raise ValueError("historical direct decision lacks complete work")
                work = measured["instructions"] + measured["rep_bytes"]
                counts[key, solver, mode, work * 444139 <= ms * 10**12] += 1
        forecast[phase] = [dict(input=k, solver=s, mode=m, within_clock=ok, trials=n)
                           for (k, s, m, ok), n in sorted(counts.items())]
    return forecast


def derive():
    protocol = load(HERE / "protocol.json")
    joint_reg, joint = registered_parent(protocol["origins"][SHARED.name], SHARED.name)
    coin_reg, coin = registered_parent(protocol["origins"][COINS.name], COINS.name)
    if (any(joint_reg[k] != coin_reg[k] for k in ("base_archive_sha256", "base_files")) or
            any(joint[k] != coin[k] for k in ("runtime", "runtime_options_id")) or
            joint["models"]["candidate"]["price"] != "444139/1000000" or
            set(joint["inputs"]) & set(coin["inputs"]) or set(joint["binaries"]) & set(coin["binaries"])):
        raise ValueError("incompatible parent studies")
    inputs, ids, solvers = (dict(joint[k]) for k in ("inputs", "problem_ids", "solvers"))
    cells = [cell for cell in joint["protocol"]["cells"] if cell[3] in ("correct", "wrong")]
    for key, ms in coin["protocol"]["nominees"].items():
        inputs[key] = dict(coin["inputs"][key], limits_ms=[ms])
        ids[key] = coin["protocol"]["problem_id"]
        solvers[key] = coin["protocol"]["solvers"]
        cells.extend([key, solver, ms, "correct"] for solver in solvers[key])
        cells.append([key, "residue", ms, "wrong"])
    cells.extend(protocol["controls"])
    plan = dict(protocol=dict(joint["protocol"], cells=cells), inputs=inputs, problem_ids=ids,
                solvers=solvers, control_problem_ids=protocol["control_problem_ids"],
                models=joint["models"], runtime=joint["runtime"], runtime_options_id=joint["runtime_options_id"],
                binaries={**joint["binaries"], **coin["binaries"]}, protocol_sha256=sha((HERE / "protocol.json").read_bytes()),
                historical_coin_forecast=historical_coverage(protocol["coin_journals"], coin))
    return plan, joint_reg, coin_reg


def environment(plan, parent, public):
    joint = load(SHARED / "plan.json")
    previous = shared_environment(joint, public)
    role = "controller" if public else "worker"
    if sha(previous) != parent["payload"][role + "-env.json"]:
        raise ValueError("previous role configuration differs from the tested bytes")
    env = json.loads(previous)
    registry = json.loads(env[REGISTRY])
    for key, problem in plan["problem_ids"].items():
        if key not in joint["inputs"]:
            data = plan["inputs"][key]
            ms, = data["limits_ms"]
            registry["cases"].append(dict(registry["cases"][0], problem_id=problem,
                                          stdin_sha256=sha(data["stdin"].encode()), time_ms=ms))
    env[REGISTRY] = json.dumps(registry)
    return (json.dumps(env, sort_keys=True, indent=2) + "\n").encode()


def build(graph_overlay, coin_overlay, output):
    plan, parent, coin_reg = derive()
    files = read_archive(graph_overlay, parent)
    coins = read_archive(coin_overlay, coin_reg)
    files.update({k: v for k, v in coins.items() if k.startswith("bin/")})
    old = b"from shared_panel import environment_for, ordinary, schedule"
    if files["guest.py"].count(old) != 1:
        raise ValueError("unexpected original public harness")
    files["guest.py"] = files["guest.py"].replace(old, old.replace(b"shared_panel", b"three_panel"))
    files["three_panel.py"] = (HERE / "three_panel.py").read_bytes()
    for role in ("controller", "worker"):
        files[role + "-env.json"] = environment(plan, parent, role == "controller")
    write_guest(HERE, output, plan, files, parent, request_builder=ordinary)


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    for name in ("graph_edit_overlay", "coin_overlay", "output"):
        args.add_argument(name, type=Path)
    options = args.parse_args()
    build(options.graph_edit_overlay, options.coin_overlay, options.output)
