"""Package the original timing references and the independently registered matched edit solvers."""
import argparse
import json
from pathlib import Path
import runpy
import tarfile

HERE = Path(__file__).resolve().parent
MEMORY = HERE.parent / "gce-v13-edit-memory"
memory = runpy.run_path(str(MEMORY / "prepare.py"))
shared = memory["src"]
sha = shared["sha"]
PUBLIC, SLOW = "edit-envelope", "edit-envelope-slow"


def load_members(archive, names):
    with tarfile.open(archive) as handle:
        return {"bin/" + name: handle.extractfile("bin/" + name).read() for name in names}


def build(original, controls, destination):
    historical = json.loads((MEMORY / "registration.json").read_bytes())
    if sha(original.read_bytes()) != historical["archive_sha256"]:
        raise ValueError("different historical solver archive")
    p = json.loads((HERE / "protocol.json").read_bytes())
    frozen = p["controlled_payload"]
    if sha(controls.read_bytes()) != frozen["sha256"]:
        raise ValueError("different matched-source solver archive")
    previous = json.loads((MEMORY / "plan.json").read_bytes())
    payload = load_members(original, previous["binaries"])
    if any(sha(content) != historical["payload"][name] for name, content in payload.items()):
        raise ValueError("incorrect historical executable")
    payload.update(load_members(controls, frozen["solvers"]))
    binaries = {name.removeprefix("bin/"): sha(data) for name, data in payload.items()}
    if set(binaries) != {n for group in p["problems"].values() for n in group["solvers"]}:
        raise ValueError("solver roles do not match the two archives")
    inputs = memory["inputs"](p)
    plan = dict(protocol=p, runtime=previous["runtime"], controller=previous["controller"], binaries=binaries,
                inputs={PUBLIC: inputs, SLOW: inputs}, original_overlay=historical["archive_sha256"])
    shared["write_overlay"](HERE, destination, plan, payload)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original", type=Path)
    parser.add_argument("controls", type=Path)
    parser.add_argument("destination", type=Path)
    a = parser.parse_args()
    build(a.original, a.controls, a.destination)
