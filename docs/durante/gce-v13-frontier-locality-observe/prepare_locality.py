"""Build the public worker overlay for the 18 registered traversal and allocation cases."""
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
PREVIOUS = HERE.parent / "gce-v13-frontier-fill-observe"
sys.path.insert(0, str(PREVIOUS))
from prepare_fill import build_cli, public_plan, require, sha


def protocol():
    raw = (HERE / "protocol.json").read_bytes()
    require(sha(raw) == "ad2ca2753a155ce7f3eb79c8fb06aec993bf06ada584aadcf7c64375ddfdc541", "different public locality inputs or forecasts")
    return json.loads(raw)


def plan():
    return public_plan(protocol(), expected_count=18)


if __name__ == "__main__":
    build_cli(HERE, plan, __doc__)
