"""Freeze the ordinary v13 coin pilot with its historical upper price."""
import argparse
from fractions import Fraction
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
GRAPH = HERE.parent / "gce-v13-paths-pilot"
EARLY = HERE.parent / "gce-v13-coin-early"
LIVE = HERE.parent / "gce-v13-coin-live"
sys.path.append(str(GRAPH))
from prepare_pilot import read_archive, sha, write_guest


def read(path):
    return json.loads(path.read_bytes())


def derive():
    proto = read(HERE / "protocol.json")
    coin_reg, parent = read(EARLY / "registration.json"), read(GRAPH / "registration.json")
    coin, historical = read(EARLY / "plan.json"), read(LIVE / "plan.json")
    if (sha((EARLY / "registration.json").read_bytes()) != proto["parent_sha256"] or
            sha((EARLY / "plan.json").read_bytes()) != coin_reg["payload"]["plan.json"] or
            sha((GRAPH / "registration.json").read_bytes()) != proto["harness_sha256"] or
            any(parent[k] != coin_reg[k] for k in ("base_archive_sha256", "base_files")) or
            historical["reference_ns_per_target"] != proto["reference_ns_per_target"]):
        raise ValueError("different registered coin clock, reference rate or public judge")
    oracle = runpy.run_path(str(LIVE / "prepare.py"))["minimum_coins"]
    inputs = {}
    for n, coins, factor in proto["inputs"]:
        size = str(n)
        ms = -(-n * Fraction(factor) * Fraction(proto["reference_ns_per_target"]) // 1_000_000)
        nominal = proto["nominees"][size]
        old_size, old_ms = proto["regression_reference"]
        center = round(Fraction(n * old_ms, old_size))
        probes = {limit for graph, solver, limit, mode in proto["cells"] if
                  graph == size and solver == "accumulator" and mode == "correct" and limit != nominal}
        if (ms != nominal or size in coin["inputs"] or size in historical["inputs"] or
                probes != {center - 1, center, center + 1} - {nominal}):
            raise ValueError("different nominees, boundary probes or prospective targets")
        limits = sorted({lim for graph, _, lim, mode in proto["cells"] if graph == size and mode != "unregistered"})
        inputs[size] = dict(stdin=f"{n} {len(coins)}\n" + " ".join(map(str, coins)) + "\n",
                            expected_stdout=f"{oracle(n, coins)}\n", limits_ms=limits)
    measured = read(HERE / "solver-build.json")
    if sha((HERE / "coins.hpp").read_bytes()) != measured["header_sha256"]:
        raise ValueError("different solver input parser")
    for name, artifact in measured["solvers"].items():
        if sha((HERE / (name + ".cpp")).read_bytes()) != artifact["source_sha256"]:
            raise ValueError("different held-out solver source")
    binaries = {**coin["binaries"], **{name: v["elf_sha256"] for name, v in measured["solvers"].items()}}
    if set(binaries) != set(proto["solvers"]) or len(set(binaries.values())) != len(binaries):
        raise ValueError("duplicate or missing submitted binary")
    model = dict(policy=coin["upper_policy"], binding=coin["upper_binding"], price=coin["upper"])
    return dict(protocol=proto, solver_build_sha256=sha((HERE / "solver-build.json").read_bytes()), runtime=coin["runtime"],
                runtime_options_id=coin["runtime_options_id"],
                models=dict(candidate=model), inputs=inputs, binaries=binaries), parent


def build(graph_overlay, previous_binaries, destination):
    plan, parent = derive()
    old = read_archive(graph_overlay, parent)
    files = {k: old[k] for k in ("controller", "guest.py", "panel.py", "coin_panel.py", "confirm_panel.py", "pilot_panel.py")}
    built = read(HERE / "solver-build.json")
    with tempfile.TemporaryDirectory() as tmp:
        for name, digest in plan["binaries"].items():
            if name in built["solvers"]:
                exe = Path(tmp) / name
                subprocess.run(["g++", *built["flags"], HERE / (name + ".cpp"), "-o", exe], check=True)
            else:
                exe = previous_binaries / name
            blob = exe.read_bytes()
            if sha(blob) != digest:
                raise ValueError("different contestant executable: " + name)
            files["bin/" + name] = blob
    write_guest(HERE, destination, plan, files, parent)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for key in ("graph_overlay", "previous_binaries", "destination"):
        cli.add_argument(key, type=Path)
    args = cli.parse_args()
    build(args.graph_overlay, args.previous_binaries, args.destination)
