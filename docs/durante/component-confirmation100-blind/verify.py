"""Verify the frozen study, with optional independent Durante checkout and wire bytes."""
import argparse
import base64
from collections import Counter
import gzip
from hashlib import sha256
import json
from pathlib import Path
import subprocess

from packet import ENTRY, read_artifacts


HERE = Path(__file__).resolve().parent
COUNTS = dict(CPP20=20, RUST2024=20, JAVA21=15, ERLANG=15, PYPY3=15, JAVASCRIPT=15)


def digest(raw):
    return sha256(raw).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verify(folder, durante=None, wires=None):
    reg = json.loads((folder / "registration.json").read_bytes())
    for name, expected in reg["source_sha256"].items():
        require(digest((folder / name).read_bytes()) == expected, name)
    raw = (folder / "request-manifest.json").read_bytes()
    require(digest(raw) == reg["request_manifest_sha256"], "request manifest")
    rows = json.loads(raw)["cases"]
    names = [c["case_id"] for c in rows]
    order = sorted(names, key=lambda name: digest(("confirmed-hundred-order-v1/" + name).encode()))
    require(len(names) == len(set(names)) == len({c["input_sha256"] for c in rows}) == 100, "duplicate inputs")
    require(names == order == reg["case_order"], "case order")
    require(Counter(c["language"] for c in rows) == COUNTS, "language counts")
    bundle = read_artifacts(folder / "artifacts.tar.gz")
    build = json.loads((folder / "build.json").read_bytes())
    require(digest((folder / "artifacts.tar.gz").read_bytes()) == build["artifact_archive_sha256"], "binary archive")
    by_source = {s: {k: digest(v) for k, v in files.items()} for s, files in bundle.items()}
    require(len(bundle) == 22 and set(by_source) == set(build["sources"]) == {c["source_sha256"] for c in rows}, "sources")
    corpus = {}
    if durante:
        frozen = subprocess.check_output(["git", "-C", durante, "show",
            reg["corpus_commit"] + ":experiments/contest_confirmation/manifest.json"])
        require(digest(frozen) == reg["corpus_manifest_sha256"] == build["source_manifest_sha256"], "Durante manifest")
        corpus = {c["case_id"]: c for c in json.loads(frozen)["cases"]}
        require(set(corpus) == set(names), "registered Durante cases")
    for c in rows:
        name, source = c["case_id"], c["source_sha256"]
        require(c["artifact_digests"] == by_source[source] == build["sources"][source]["artifact_sha256"], name)
        require(ENTRY[c["language"]] == c["entry_point"], name)
        if corpus:
            original = corpus[name]
            require(all(original[k] == c[k] for k in ("language", "problem", "variant", "source_sha256")), name)
            require((original["stdin_sha256"], original["stdout_sha256"]) == (c["input_sha256"], c["expected_sha256"]), name)
        if wires:
            wire = gzip.decompress((wires / (name + ".json.gz")).read_bytes())
            require(digest(wire) == c["request_sha256"], name)
            body = json.loads(wire)
            require(body["entry_point"] == c["entry_point"] and body["lang"] == c["language"], name)
            require(digest(body["stdin"].encode()) == c["input_sha256"], name)
            require(digest(body["expected_stdout"].encode()) == c["expected_sha256"], name)
            payloads = {b["name"]: base64.b64decode(b["data_b64"], validate=True) for b in body["binaries"]}
            require(len(payloads) == len(body["binaries"]) and payloads == bundle[source], name)
            require(body["limits"] == dict(time_ms=20000, memory_mb=1536, wall_time_ms=60000, output_bytes=2 << 20)
                    and body["capture_limits"] == dict(stdout_bytes=2 << 20), name)
    return reg, {c["case_id"]: c for c in rows}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--durante", type=Path)
    parser.add_argument("--wires", type=Path)
    args = parser.parse_args()
    verify(HERE, args.durante, args.wires)
    print("Verified the 100 registered cases and 22 solver artifacts.")
