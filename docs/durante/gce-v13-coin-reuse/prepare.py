"""Prepare an Aonohako workload overlay from registered Durante store-reuse binaries."""
import argparse
import hashlib
import json
from pathlib import Path
import runpy
import tarfile

HERE = Path(__file__).resolve().parent
base = runpy.run_path(str(HERE.parent / "gce-v13-coin-interval/prepare.py"))
ARCHIVE = "8b62463c3b18a961efafc50fc522179c4bd45de588758510d8160b6d20a17958"


def build(source, destination):
    with source.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != ARCHIVE:
            raise ValueError("unexpected registered Durante archive")
    protocol = json.loads((HERE / "protocol.json").read_bytes())
    size, = protocol["sizes"]
    payload, hashes = {}, {}
    with tarfile.open(source) as archive:
        frozen = json.load(archive.extractfile("plan.json"))
        for name, group in protocol["problems"].items():
            data = base["coin_input"](size, group["base"])
            original = archive.extractfile("inputs/" + name).read()
            if data["stdin"].encode() != original:
                raise ValueError("registered input differs")
            for solver in group["solvers"]:
                case = frozen["cases"][name + "-" + solver]
                file = archive.extractfile("bin/" + name + "-" + solver).read()
                h = base["sha"](file)
                if (hashes.setdefault(solver, h) != h or case["elf_sha256"] != h or
                        case["stdin_sha256"] != base["sha"](original) or
                        case["expected_sha256"] != base["sha"](data["expected_stdout"].encode())):
                    raise ValueError("registered executable, input or answer differs")
                payload["bin/" + solver] = file
    base["write_study"](HERE, destination, payload, hashes, {"probe_archive_sha256": ARCHIVE})


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    build(args.source, args.output)
