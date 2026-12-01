"""Combine the exact registered reference probes and live worker into one bootstrap package."""
import argparse
import gzip
from hashlib import sha256
import io
import json
from pathlib import Path
import tarfile

HERE = Path(__file__).resolve().parent
STUDIES = {"probes": "cloud-run-global-probes", "live": "cloud-run-native-cutoffs"}


def digest(data):
    return sha256(data).hexdigest()


def encode(value):
    return (json.dumps(value, sort_keys=True, indent=2) + "\n").encode()


def members(path, registration):
    payload = path.read_bytes()
    if digest(payload) != registration["payload_sha256"]:
        raise ValueError("different sealed payload")
    files = {}
    with tarfile.open(fileobj=io.BytesIO(payload), mode="r:gz") as archive:
        for member in archive:
            name = Path(member.name)
            if name.is_absolute() or ".." in name.parts or name.as_posix() in files or not member.isfile():
                raise ValueError("invalid registered archive member")
            files[name.as_posix()] = (archive.extractfile(member).read(), member.mode)
    data = files["panel.json"][0]
    if digest(data) != registration["panel_sha256"]:
        raise ValueError("different original panel")
    return files, json.loads(data)


def assemble(probes, live, output, registration):
    old = {k: json.loads((HERE.parent / study / "registration.json").read_bytes())
           for k, study in STUDIES.items()}
    files = {}
    panels = {}
    for key, archive in (("probes", probes), ("live", live)):
        sealed, panels[key] = members(archive, old[key])
        files.update({f"{key}/{name}": member for name, member in sealed.items()})
    controls = old["probes"]["control_keys"]
    cases = [{k: v for k, v in row.items() if k != "stdin"} for row in panels["live"]["cases"]
             if row["limit_ms"] == 2000 and row["case"].endswith("-2000")]
    if len(set(controls)) != 24 or len({r["case"] for r in cases}) != 7:
        raise ValueError("different control or live enrollment")
    panel = {
        "controls": controls, "cases": cases,
        "probe_payload_sha256": old["probes"]["payload_sha256"],
        "probe_panel_sha256": old["probes"]["panel_sha256"],
        "live_payload_sha256": old["live"]["payload_sha256"],
        "live_panel_sha256": old["live"]["panel_sha256"],
        "worker_sha256": panels["live"]["worker_sha256"],
        "runtime_bundle_sha256": old["probes"]["runtime_bundle_sha256"],
        "image": old["probes"]["image"],
        "guest_sha256": digest((HERE / "guest.py").read_bytes()),
    }
    panel_data = encode(panel)
    files["panel.json"] = (panel_data, 0o644)
    files["guest.py"] = ((HERE / "guest.py").read_bytes(), 0o644)
    with output.open("wb") as out, gzip.GzipFile(filename="", mode="wb", fileobj=out, mtime=0) as gz:
        with tarfile.open(mode="w|", fileobj=gz) as archive:
            for name, (content, mode) in sorted(files.items()):
                info = tarfile.TarInfo(name)
                info.mode, info.size = mode, len(content)
                archive.addfile(info, io.BytesIO(content))
    registration.write_bytes(encode(panel | {"payload_sha256": digest(output.read_bytes()),
                                            "panel_sha256": digest(panel_data)}))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("probes", type=Path)
    cli.add_argument("live", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--registration", type=Path, default=HERE / "registration.json")
    args = cli.parse_args()
    assemble(args.probes, args.live, args.output, args.registration)
