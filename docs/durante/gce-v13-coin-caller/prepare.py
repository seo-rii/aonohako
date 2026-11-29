"""Freeze a caller-timed transfer of the registered minimum-coins clocks."""
import argparse
from fractions import Fraction
import gzip
import hashlib
import io
import json
from pathlib import Path
import runpy
import tarfile

HERE = Path(__file__).resolve().parent
PARENT = HERE.parent / "gce-v13-coin-early"
LIVE = HERE.parent / "gce-v13-coin-live"
PARENT_REGISTRATION = "1ce0f42a73bd69fa7fce5880f21b97f92776acb2a691bb8c26fbe22354bd0df9"
NEW_INPUTS = [[1930067, [1, 11, 31, 53, 107, 263]], [3310033, [1, 7, 67, 131, 1033, 5231]]]


def read(path):
    return json.loads(path.read_bytes())


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encode(obj):
    return (json.dumps(obj, indent=2) + "\n").encode()


def plan():
    registration = read(PARENT / "registration.json")
    if sha((PARENT / "registration.json").read_bytes()) != PARENT_REGISTRATION:
        raise ValueError("different parent registration")
    if sha((PARENT / "plan.json").read_bytes()) != registration["payload"]["plan.json"]:
        raise ValueError("different parent plan")
    frozen = read(PARENT / "plan.json")
    proto = frozen["protocol"]
    oracle = runpy.run_path(str(LIVE / "prepare.py"))["minimum_coins"]
    reference = Fraction(read(LIVE / "plan.json")["reference_ns_per_target"])
    inputs = {}
    for target, coins in NEW_INPUTS:
        limits = [-(-Fraction(factor) * reference * target // 1_000_000) for factor in proto["factors"]]
        if str(target) in frozen["inputs"] or len(set(limits)) != len(limits):
            raise ValueError("expected unseen input and distinct deadlines")
        inputs[str(target)] = dict(stdin=f"{target} {len(coins)}\n" + " ".join(map(str, coins)) + "\n",
                                   expected_stdout=f"{oracle(target, coins)}\n", limits_ms=limits, grid_ms=limits)
    focus = proto["target"]
    inputs[focus] = frozen["inputs"][focus]
    frozen["inputs"] = inputs
    proto["inputs"] = NEW_INPUTS
    proto["design"] = ("Rotate matched native, lower-price and adaptive-price arms. Immediately run a distinct native "
                       "fallback after each deferral. Measure CLOCK_MONOTONIC throughout each whole arm, from base64 "
                       "preparation through public /execute receipt, streamed stdout parsing and routing, including each "
                       "fallback. Preload the immutable executable bytes. Exclude tracing, checksums and recording.")
    proto["qualification"] = ("On each fresh CPU1 Milan guest require at least 5% lower aggregate adaptive caller time "
                              "than baseline on the 96 new-input trials, at least 90% of baseline direct coverage, "
                              "zero incorrect direct decisions and zero direct decisions on native-mixed cells. Require "
                              "at least one direct AC and one in-flight lower-clock TLE. Report paired ratios to native, "
                              "clock and fallback CPU, caller percentiles and independent fallback disagreements. "
                              "Report the historical 17 ms focus separately.")
    return frozen


def build(source, dest):
    parent = read(PARENT / "registration.json")
    if sha(source.read_bytes()) != parent["archive_sha256"]:
        raise ValueError("different parent guest archive")
    frozen = plan()
    with tarfile.open(source) as archive:
        files = {item.name: archive.extractfile(item).read() for item in archive}
    if {k: sha(v) for k, v in files.items()} != parent["payload"]:
        raise ValueError("different parent files")
    files.update({"guest.py": (HERE / "guest.py").read_bytes(), "plan.json": encode(frozen)})
    with dest.open("xb") as raw, gzip.GzipFile(fileobj=raw, filename="", mtime=0, mode="wb") as gz:
        with tarfile.open(fileobj=gz, mode="w|") as archive:
            for name, data in sorted(files.items()):
                item = tarfile.TarInfo(name)
                item.size = len(data)
                item.mode = 0o755 if name.startswith("bin/") else 0o644
                archive.addfile(item, io.BytesIO(data))
    reg = {**parent, "archive_sha256": sha(dest.read_bytes()), "payload": {k: sha(v) for k, v in files.items()}}
    (HERE / "plan.json").write_bytes(files["plan.json"])
    (HERE / "registration.json").write_bytes(encode(reg))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("dest", type=Path)
    args = parser.parse_args()
    build(args.source, args.dest)
