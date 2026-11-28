"""Build only the coin-specific overlay from two previously sealed guest archives."""
import argparse
import gzip
import hashlib
import io
import json
from pathlib import Path
import tarfile

HERE = Path(__file__).resolve().parent
BASE = "2f4dbfcde408a61dbcb6f1c00016148b0cb2a6061d4e906e4ae243a0ec3eb4a3"
COINS = "a03370b8855bc8c55d3421a7c8ec9a404a95bcc944060c5486fbde87b5df96e4"
BASE_FILES = ("bootstrap.sh", "controller", "guest.py", "guest.sh", "operator.json",
              "runtime.squashfs", "verify_durante_observation.py")


def encoded(value):
    return (json.dumps(value, indent=2) + "\n").encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def build(base, coins, overlay):
    if digest(base) != BASE or digest(coins) != COINS:
        raise ValueError("original registration archive SHA-256 mismatch")
    proto = json.loads((HERE / "protocol.json").read_bytes())
    with tarfile.open(base) as archive:
        inherited = json.load(archive.extractfile("plan.json"))
        base_hashes = {key: hashlib.file_digest(archive.extractfile(key), "sha256").hexdigest()
                       for key in BASE_FILES}
    with tarfile.open(coins) as archive:
        stdin = archive.extractfile("inputs/beyond").read().decode()
        artifacts = {solver: archive.extractfile("bin/" + solver + "-beyond").read()
                     for solver in proto["problems"]["minimum-coins"]["solvers"]}
    amount, count, *denominations = map(int, stdin.split())
    if (amount, count, denominations) != (2097169, 6, [1, 3, 9, 27, 81, 243]):
        raise ValueError("different registered coin input")
    # In a powers-of-three system, replacing three smaller coins always saves two.
    remaining, minimum = amount, 0
    for denomination in reversed(denominations):
        quotient, remaining = divmod(remaining, denomination)
        minimum += quotient
    plan = dict(protocol=proto, controller=inherited["controller"], runtime=inherited["runtime"],
                binaries={key: sha(data) for key, data in artifacts.items()},
                inputs={"minimum-coins": {str(amount): dict(stdin=stdin, expected_stdout=f"{minimum}\n")}})
    payload = {**{"bin/" + k: v for k, v in artifacts.items()}, "plan.json": encoded(plan)}
    with overlay.open("xb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", filename="", mtime=0) as gz:
        with tarfile.open(fileobj=gz, mode="w|") as output:
            for name, data in sorted(payload.items()):
                info = tarfile.TarInfo(name)
                info.mode = 0o755 if name.startswith("bin/") else 0o644
                info.size = len(data)
                output.addfile(info, io.BytesIO(data))
    (HERE / "plan.json").write_bytes(payload["plan.json"])
    (HERE / "registration.json").write_bytes(encoded(dict(
        archive_sha256=digest(overlay), payload={k: sha(v) for k, v in payload.items()},
        base_archive_sha256=BASE, base_files=base_hashes, coins_archive_sha256=COINS,
        expected_rows={".": 18})))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    for name in ("base", "coins", "overlay"):
        ap.add_argument(name, type=Path)
    args = ap.parse_args()
    build(args.base, args.coins, args.overlay)
