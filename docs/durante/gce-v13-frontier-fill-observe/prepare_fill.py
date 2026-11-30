"""Package the registered fill holdouts for the unchanged public observation worker."""
import argparse
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
PREVIOUS = HERE.parent / "gce-v13-frontier-short-observe"
sys.path.insert(0, str(PREVIOUS))
from prepare import build_overlay, public_plan, require, sha


def protocol():
    raw = (HERE / "protocol.json").read_bytes()
    require(sha(raw) == "44749aa7f07547e973e028257afa852d4dc2250b410d80a9a3a6efbd1e04664f", "different frozen model or inputs")
    return json.loads(raw)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("controller", "solver", "destination"):
        cli.add_argument(name, type=Path)
    args = cli.parse_args()
    reg = build_overlay(*public_plan(protocol()), args.controller, args.solver, args.destination)
    path = HERE / "registration.json"
    if path.exists():
        require(path.read_bytes() == reg, "different public payload")
    else:
        path.write_bytes(reg)
