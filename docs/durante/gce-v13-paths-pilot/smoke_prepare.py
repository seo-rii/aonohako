"""Build the third-boot smoke from the replay CLI exports and the registered pilot guest."""
import argparse
import gzip
import io
import json
from pathlib import Path
import subprocess
import sys
import tarfile

from prepare_pilot import HERE, encode, read_archive, sha


def exported(role, exporter=HERE / "replay_pilot.py"):
    return subprocess.check_output([sys.executable, "-B", exporter, "--" + role + "-env"])


def select(plan, result):
    cells = []
    for size, limit in plan["protocol"]["nominees"].items():
        summary = result["nominees"][size]
        for mode in ("correct", "wrong"):
            cells.append([size, "radix", limit, mode])
        if summary["qualified"]:
            confirmed = sorted(name for name, stats in summary["solvers"].items() if stats["routes"].get("confirmed"))
            slow = confirmed[0] if confirmed else "block8"
            if slow != "radix":
                cells.append([size, slow, limit, "correct"])
    cells.extend(cell for cell in plan["protocol"]["cells"] if cell[-1] in ("tight", "unregistered"))
    return cells


def build(source, destination, folder, *, study=HERE, select_cells=select, exporter=HERE / "replay_pilot.py"):
    parent = json.loads((study / "registration.json").read_bytes())
    blobs = read_archive(source, parent)
    plan = json.loads(blobs["plan.json"])
    result = json.loads((study / "results.json").read_bytes())
    if not any(r["qualified"] for r in result["nominees"].values()):
        raise ValueError("no qualified worker environment for a third-boot trial")
    cells = select_cells(plan, result)
    plan["protocol"] = dict(plan["protocol"], arms=["candidate"], cells=cells, repetitions=2)
    plan["exports"] = {}
    for role in ("controller", "worker"):
        raw = exported(role, exporter)
        plan["exports"][role] = sha(raw)
        blobs[role+"-env.json"] = raw
    blobs["smoke_panel.py"] = (HERE / "smoke_panel.py").read_bytes()
    statement = b"from pilot_panel import environment_for, ordinary, schedule"
    if blobs["guest.py"].count(statement) != 1:
        raise ValueError("different pilot request harness")
    blobs["guest.py"] = blobs["guest.py"].replace(statement, statement.replace(b"pilot_panel", b"smoke_panel"))
    blobs["plan.json"] = encode(plan)
    with destination.open("xb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", filename="", mtime=0) as gz, tarfile.open(fileobj=gz, mode="w|") as out:
        for name, blob in sorted(blobs.items()):
            item = tarfile.TarInfo(name)
            item.size = len(blob)
            item.mode = 0o755 if name == "controller" or name.startswith("bin/") else 0o644
            out.addfile(item, io.BytesIO(blob))
    keys = [json.dumps(cell, separators=(",", ":")) for cell in cells]
    reg = dict(archive_sha256=sha(destination.read_bytes()), payload={k: sha(v) for k, v in blobs.items()},
               base_files=parent["base_files"], base_archive_sha256=parent["base_archive_sha256"],
               expected_rows={".": 2 * len(cells)}, request_sha256={k: parent["request_sha256"][k] for k in keys})
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "plan.json").write_bytes(blobs["plan.json"])
    (folder / "registration.json").write_bytes(encode(reg))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pilot_overlay", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--folder", type=Path, default=HERE / "smoke")
    args = parser.parse_args()
    build(args.pilot_overlay, args.destination, args.folder)
