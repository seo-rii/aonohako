"""Prepare the two held-out coin inputs using the previously registered binary overlay."""
import argparse
import gzip
import hashlib
import io
import json
from pathlib import Path
import tarfile

HERE = Path(__file__).resolve().parent
PAIR = HERE.parent / "gce-v13-paired-reference"
COIN_OVERLAY = "03db8554c6dbbfe7e638abe25ad9e9eeb827fffa0c87f50ee9cb37999c05312d"
ELFS = {"coin-first": "975978ea3b5530fd01b5daf3de232274aac5a50e1c7a620a7cde0a934926dcf0",
        "amount-first": "066a8e9ddbf033919dd676cfd983d8b249d82aa39fe8881f92ce10cf1e13fb8d"}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def json_bytes(value):
    return (json.dumps(value, indent=2) + "\n").encode()


def coin_input(target, base):
    denominations = [base ** i for i in range(6)]
    change, minimum = target, 0
    for coin in reversed(denominations):
        count, change = divmod(change, coin)
        minimum += count
    return dict(stdin=f"{target} 6\n" + " ".join(map(str, denominations)) + "\n",
                expected_stdout=f"{minimum}\n")


def build(source, destination, study=HERE):
    data = source.read_bytes()
    if sha(data) != COIN_OVERLAY:
        raise ValueError("unexpected coin binary archive")
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        payload = {"bin/" + solver: archive.extractfile("bin/" + solver).read() for solver in ELFS}
    if any(sha(payload["bin/" + solver]) != value for solver, value in ELFS.items()):
        raise ValueError("unexpected coin executable")
    write_study(study, destination, payload, ELFS, {"coin_overlay_sha256": COIN_OVERLAY})


def write_study(study, destination, payload, binary_hashes, provenance):
    proto = json.loads((study / "protocol.json").read_bytes())
    source_plan = json.loads((PAIR / "plan.json").read_bytes())
    registration = json.loads((PAIR / "registration.json").read_bytes())
    plan = dict(protocol=proto, controller=source_plan["controller"], runtime=source_plan["runtime"], binaries=binary_hashes,
                inputs={name: {str(size): coin_input(size, problem["base"]) for size in proto["sizes"]}
                        for name, problem in proto["problems"].items()})
    payload["plan.json"] = json_bytes(plan)
    with destination.open("xb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", filename="", mtime=0) as gz:
        with tarfile.open(fileobj=gz, mode="w|") as archive:
            for key, value in sorted(payload.items()):
                header = tarfile.TarInfo(key)
                header.mode = 0o755 if key.startswith("bin/") else 0o644
                header.size = len(value)
                archive.addfile(header, io.BytesIO(value))
    required = ("bootstrap.sh", "controller", "guest.py", "guest.sh", "operator.json",
                "runtime.squashfs", "verify_durante_observation.py")
    n_refs = proto["reference_repeats_before"] + proto["reference_repeats_after"]
    n_alts = (1 + len(proto["factors"])) * proto["alternative_repeats"]
    n_rows = len(proto["sizes"]) * sum(n_refs + n_alts * (len(p["solvers"]) - 1) for p in proto["problems"].values())
    reg = dict(archive_sha256=sha(destination.read_bytes()), payload={k:sha(v) for k,v in payload.items()},
               base_archive_sha256=registration["archive_sha256"], base_files={k:registration["payload"][k] for k in required},
               **provenance, expected_rows={".": n_rows})
    (study / "plan.json").write_bytes(payload["plan.json"])
    (study / "registration.json").write_bytes(json_bytes(reg))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("coin_overlay", type=Path)
    p.add_argument("output_overlay", type=Path)
    p.add_argument("--study", type=Path, default=HERE, help="directory containing the target protocol")
    args = p.parse_args()
    build(args.coin_overlay, args.output_overlay, args.study)
