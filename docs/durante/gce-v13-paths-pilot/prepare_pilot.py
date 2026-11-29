"""Rebuild the registered two-overlay experiment from immutable graph study inputs."""
import argparse
import base64
import gzip
import hashlib
import io
import json
from pathlib import Path
import subprocess
import tarfile

import pilot_panel

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
HOLDOUT = "gce-v13-paths-holdouts"
CONFIRM = "gce-v13-paths-confirm"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encode(value):
    return (json.dumps(value, indent=2) + "\n").encode()


def registered_parent(source, study):
    names = ("registration.json", "plan.json")
    folder = HERE.parent / study
    if all((folder / name).is_file() for name in names):
        registration, plan = [(folder / name).read_bytes() for name in names]
        if sha(registration) == source["registration_sha256"]:
            registered = json.loads(registration)
            if sha(plan) == registered["payload"]["plan.json"]:
                return registered, json.loads(plan)
    # A later checkout may include a new version of a historical study.
    # A source archive can replay whenever it includes the pinned bytes.
    if not (REPO / ".git").exists():
        raise ValueError(f"source archive lacks the pinned {study} registration or plan")
    registration, plan = [subprocess.check_output(
        ["git", "show", f"{source['commit']}:docs/durante/{study}/{name}"], cwd=REPO) for name in names]
    if sha(registration) != source["registration_sha256"]:
        raise ValueError(f"different {study} registration")
    registration = json.loads(registration)
    if sha(plan) != registration["payload"]["plan.json"]:
        raise ValueError(f"different {study} plan")
    return registration, json.loads(plan)


def derive():
    protocol = json.loads((HERE / "protocol.json").read_bytes())
    held_reg, held = registered_parent(protocol["holdouts"], HOLDOUT)
    ref_reg, ref = registered_parent(protocol["ordinary_graphs"], CONFIRM)
    if (held["upper"] != ref["models"]["corrected"]["price"] or held["runtime"] != ref["runtime"] or
            any(held_reg[k] != ref_reg[k] for k in ("base_archive_sha256", "base_files"))):
        raise ValueError("incompatible graph clocks or sealed runtime")
    inputs = {}
    for size, nominee in protocol["nominees"].items():
        item = held["inputs"][size]
        maximum = max(ms for ms in item["limits_ms"] if ms < held["protocol"]["ample_ms"])
        if maximum != nominee:
            raise ValueError("pilot must use each previously registered maximum bounded deadline")
        limits = sorted({ms for graph, _, ms, mode in protocol["cells"] if size == graph and mode != "unregistered"})
        inputs[size] = dict(stdin=item["stdin"], expected_stdout=item["expected_stdout"], limits_ms=limits)
    binaries = dict(ref["binaries"], **held["binaries"])
    return dict(protocol=protocol, inputs=inputs, binaries=binaries, runtime=held["runtime"],
                runtime_options_id=ref["runtime_options_id"], models=dict(candidate=ref["models"]["corrected"])), ref_reg


def read_archive(path, registration):
    if sha(path.read_bytes()) != registration["archive_sha256"]:
        raise ValueError(f"different archive {path}")
    with tarfile.open(path) as source:
        blobs = {}
        for item in source:
            if not item.isfile() or item.name in blobs:
                raise ValueError("unexpected archive member")
            blobs[item.name] = source.extractfile(item).read()
    if {name: sha(blob) for name, blob in blobs.items()} != registration["payload"]:
        raise ValueError("archive files differ from source manifest")
    return blobs


def build(ordinary_overlay, held_overlay, controller, destination):
    plan, parent = derive()
    proto = plan["protocol"]
    old = read_archive(ordinary_overlay, parent)
    new = read_archive(held_overlay, registered_parent(proto["holdouts"], HOLDOUT)[0])
    blobs = {name: old[name] for name in ("guest.py", "confirm_panel.py", "coin_panel.py", "panel.py")}
    for name, digest in plan["binaries"].items():
        key = "bin/" + name
        blobs[key] = (old if key in old else new)[key]
        if sha(blobs[key]) != digest:
            raise ValueError("contestant executable differs from registered bytes")
    original = b"from confirm_panel import environment_for, ordinary, schedule"
    if blobs["guest.py"].count(original) != 1:
        raise ValueError("different public controller harness")
    blobs["guest.py"] = blobs["guest.py"].replace(original, original.replace(b"confirm_panel", b"pilot_panel"))
    blobs["controller"] = controller.read_bytes()
    if sha(blobs["controller"]) != proto["controller_sha256"]:
        raise ValueError("different controller executable")
    blobs["pilot_panel.py"] = (HERE / "pilot_panel.py").read_bytes()
    write_guest(HERE, destination, plan, blobs, parent)


def write_guest(folder, destination, plan, blobs, parent, *, request_builder=pilot_panel.ordinary):
    proto = plan["protocol"]
    blobs["plan.json"] = encode(plan)
    with destination.open("xb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", filename="", mtime=0) as gz, tarfile.open(fileobj=gz, mode="w|") as out:
        for name, blob in sorted(blobs.items()):
            item = tarfile.TarInfo(name)
            item.size = len(blob)
            item.mode = 0o755 if name == "controller" or name.startswith("bin/") else 0o644
            out.addfile(item, io.BytesIO(blob))
    identities = {}
    for cell in proto["cells"]:
        binary = blobs["bin/" + cell[1]]
        artifact = dict(name="Main", mode="exec", data_b64=base64.b64encode(binary).decode())
        body = request_builder(plan, cell, artifact)
        identities[json.dumps(cell, separators=(",", ":"))] = sha(json.dumps(body).encode())
    rows = len(proto["cells"]) * len(proto["arms"]) * proto["repetitions"]
    reg = dict(archive_sha256=sha(destination.read_bytes()), payload={k: sha(v) for k, v in blobs.items()},
               base_files=parent["base_files"], base_archive_sha256=parent["base_archive_sha256"],
               expected_rows={".": rows}, request_sha256=identities)
    (folder / "plan.json").write_bytes(blobs["plan.json"])
    (folder / "registration.json").write_bytes(encode(reg))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("ordinary_overlay", "held_overlay", "controller", "destination"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    build(args.ordinary_overlay, args.held_overlay, args.controller, args.destination)
