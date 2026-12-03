"""Bind the Durante confirmation 100-case corpus export to exact ordinary Aonohako HTTP bodies."""

import argparse
import base64
import gzip
import hashlib
import json
from pathlib import Path
import re
import tarfile


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def pretty(value):
    return (json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + "\n").encode()


ENTRY = {"CPP20": "Main", "RUST2024": "Main", "JAVA21": "Main", "ERLANG": "sol:main",
         "JAVASCRIPT": "Main.js", "PYPY3": "Main.py"}


def read_artifacts(path):
    groups = {}
    with tarfile.open(path, "r:gz") as archive:
        for member in archive:
            match = re.fullmatch(r"([0-9a-f]{64})/([A-Za-z0-9.$_-]+)", member.name)
            if not match or not member.isfile():
                raise ValueError("invalid submission artifact entry")
            files = groups.setdefault(match[1], {})
            if match[2] in files:
                raise ValueError("duplicate submission artifact")
            files[match[2]] = archive.extractfile(member).read()
    return groups


def materialize(export, artifacts, destination):
    rows = json.loads((export / "manifest.json").read_bytes())["cases"]
    groups = read_artifacts(artifacts)
    ids = [r["case_id"] for r in rows]
    if (len(rows) != 100 or len(set(ids)) != len(ids) or len(set(r["stdin_sha256"] for r in rows)) != len(ids)
            or set(groups) != {r["source_sha256"] for r in rows}):
        raise ValueError("inconsistent registered input or binary set")
    destination.mkdir(exist_ok=False)
    cases = []
    for r in sorted(rows, key=lambda row: digest(("confirmed-hundred-order-v1/" + row["case_id"]).encode())):
        name = r["case_id"]
        if not re.fullmatch(r"[a-z0-9-]+", name) or r["language"] not in ENTRY:
            raise ValueError("unexpected submission case")
        data = (export / (name + ".in")).read_bytes()
        answer = (export / (name + ".out")).read_bytes()
        if digest(data) != r["stdin_sha256"] or digest(answer) != r["stdout_sha256"]:
            raise ValueError("input or expected output differs from registered hashes")
        files = groups[r["source_sha256"]]
        entry = ENTRY[r["language"]]
        body = dict(lang=r["language"], problem_id="component-live-" + name, entry_point=entry, stdin=data.decode(),
                    binaries=[dict(name=k, data_b64=base64.b64encode(v).decode()) for k, v in sorted(files.items())],
                    emit_logs=True, capture_limits=dict(stdout_bytes=2 << 20), expected_stdout=answer.decode(),
                    limits=dict(time_ms=20000, memory_mb=1536, wall_time_ms=60000, output_bytes=2 << 20))
        wire = json.dumps(body, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
        if len(wire) >= 30 << 20 or len(answer) > 2 << 20:
            raise ValueError("case exceeds transport or native capture limit")
        (destination / (name + ".json.gz")).write_bytes(gzip.compress(wire, compresslevel=6, mtime=0))
        cases.append(dict(case_id=name, problem=r["problem"], variant=r["variant"], language=r["language"],
                          entry_point=entry, source_sha256=r["source_sha256"], request_sha256=digest(wire),
                          input_sha256=r["stdin_sha256"], expected_sha256=r["stdout_sha256"],
                          artifact_digests={k: digest(v) for k, v in sorted(files.items())}))
    (destination / "manifest.json").write_bytes(pretty(dict(cases=cases)))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    for arg in ("export", "artifacts", "destination"):
        ap.add_argument(arg, type=Path)
    args = ap.parse_args()
    materialize(args.export, args.artifacts, args.destination)
