"""Rebuild or replay the final minimum-coins operator settings on an independent guest."""
import argparse
from functools import partial
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "gce-v13-paths-pilot"))
from smoke_prepare import build
from smoke_replay import AC, TLE, WA, read, replay, require

EXPORTER = HERE / "replay_coins.py"
FROZEN_COMMIT = "014566ab578a535ce15dcf87bb2463c6f497fd6c"
REGISTRATION_SHA256 = "dc2e73c9086a092ecf4d92d973b81ace7d9d583b9830eddefcd042dda8288d9e"


def select_cells(plan, result):
    selected = []
    protocol = plan["protocol"]
    for size, limit in protocol["nominees"].items():
        selected.extend([[size, "residue", limit, mode] for mode in ("correct", "wrong")])
        nominee = result["nominees"][size]
        if nominee["qualified"]:
            # Exercise a confirmed AC and a confirmed TLE where the preceding
            # two boots saw a stable confirmation and stable native verdict.
            stable = {}
            for solver, stats in sorted(nominee["solvers"].items()):
                if set(stats["routes"]) == {"confirmed"} and len(stats["native_controls"]) == 1:
                    verdict = next(iter(stats["native_controls"]))
                    stable.setdefault(verdict, solver)
            selected.extend([size, solver, limit, "correct"] for solver in stable.values())
        # The widest boundary probe for each input must be ordinary native after export.
        probes = [cell for cell in protocol["cells"] if cell[0] == size and cell[3] == "correct" and cell[2] != limit]
        if probes:
            selected.append(max(probes, key=lambda cell: cell[2]))
    selected.extend(cell for cell in protocol["cells"] if cell[3] in ("tight", "unregistered"))
    return selected


def expected(result, cell, nominees):
    size, solver, ms, mode = cell
    if mode == "tight":
        return "native", {TLE}
    if mode == "unregistered":
        return "native", {AC}
    if ms != nominees[size]:
        return "native", {AC, TLE}
    nominee = result["nominees"][size]
    if not nominee["qualified"]:
        return "native", {WA if mode == "wrong" else AC}
    if solver == "residue":
        return "direct", {WA if mode == "wrong" else AC}
    return "confirmed", set(nominee["solvers"][solver]["native_controls"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    builder = commands.add_parser("build")
    builder.add_argument("pilot_overlay", type=Path)
    builder.add_argument("destination", type=Path)
    builder.add_argument("--folder", type=Path, default=HERE / "smoke")
    checker = commands.add_parser("replay")
    checker.add_argument("--verify", action="store_true")
    checker.add_argument("--payload", type=Path)
    args = parser.parse_args()
    if args.command == "build":
        build(args.pilot_overlay, args.destination, args.folder, study=HERE, select_cells=select_cells, exporter=EXPORTER)
    else:
        limits = read(HERE / "protocol.json")["nominees"]
        result = replay(args.payload, study=HERE, select_cells=select_cells, exporter=EXPORTER,
                        expected_outcome=partial(expected, nominees=limits), frozen_commit=FROZEN_COMMIT,
                        registration_sha256=REGISTRATION_SHA256)
        if args.verify:
            require(result == read(HERE / "smoke/results.json") and result["passes"], "different final export outcomes")
            print(f"Verified {result['http_requests']} ordinary calls using the final minimum-coins settings.")
        else:
            print(json.dumps(result, indent=2))
