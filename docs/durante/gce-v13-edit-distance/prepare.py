"""Compile four C++20 edit-distance solvers and prepare the registered v13 guest overlay."""
import argparse
import gzip
import hashlib
import io
import json
from pathlib import Path
import subprocess
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
PAIR = HERE.parent / "gce-v13-paired-reference"
DEFINES = {"two-row": "TWO_ROWS", "full-table": "FULL_TABLE", "one-row": "ONE_ROW",
           "antidiagonal": "ANTIDIAGONAL"}
FLAGS = ["-std=c++20", "-O2", "-static", "-s", "-Wl,--build-id=none"]


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encoded(obj):
    return (json.dumps(obj, indent=2) + "\n").encode()


def text(size, state, alphabet):
    letters = []
    for _ in range(size):
        state ^= (state << 13) & 0xffffffff
        state ^= state >> 17
        state ^= (state << 5) & 0xffffffff
        letters.append(alphabet[state % len(alphabet)])
    return "".join(letters)


def bit_distance(pattern, subject):
    # Bit-vector Levenshtein recurrence, with one bit per position of the pattern.
    if not pattern:
        return len(subject)
    matches = {}
    for i, ch in enumerate(pattern):
        matches[ch] = matches.get(ch, 0) | (1 << i)
    pv, mv, score = ~0, 0, len(pattern)
    last = 1 << (score - 1)
    for ch in subject:
        eq = matches.get(ch, 0)
        xv = eq | mv
        xh = (((eq & pv) + pv) ^ pv) | eq
        ph, mh = mv | ~(xh | pv), pv & xh
        score += int(bool(ph & last)) - int(bool(mh & last))
        ph, mh = (ph << 1) | 1, mh << 1
        pv, mv = mh | ~(xv | ph), ph & xv
    return score


def inputs(protocol):
    first, second = protocol["sizes"]
    gen = protocol["strings"]
    a = text(first, gen["seed_first"], gen["alphabet"])
    b = text(second, gen["seed_second"], gen["alphabet"])
    return {str(len(x)): dict(stdin=f"{x}\n{y}\n", expected_stdout=f"{bit_distance(x, y)}\n")
            for x, y in [(a, b), (b, a)]}


def build(destination, compiler):
    protocol = json.loads((HERE / "protocol.json").read_bytes())
    cases = inputs(protocol)
    source = json.loads((PAIR / "plan.json").read_bytes())
    payload, binaries = {}, {}
    with tempfile.TemporaryDirectory() as tmp:
        for name, macro in DEFINES.items():
            exe = Path(tmp) / name
            subprocess.run([compiler, *FLAGS, "-D" + macro, HERE / "edit.cpp", "-o", exe], check=True)
            for c in [*cases.values(), dict(stdin="kitten\nsitting\n", expected_stdout="3\n"),
                      dict(stdin="\nx\n", expected_stdout="1\n"), dict(stdin="x\n\n", expected_stdout="1\n")]:
                if subprocess.check_output([exe], input=c["stdin"].encode(), timeout=30) != c["expected_stdout"].encode():
                    raise ValueError("solver disagrees with oracle: " + name)
            data = exe.read_bytes()
            binaries[name] = sha(data)
            payload["bin/" + name] = data
    plan = dict(protocol=protocol, runtime=source["runtime"], controller=source["controller"],
                compiler=subprocess.check_output([compiler, "-dumpfullversion"], text=True).strip(),
                flags=FLAGS, source_sha256=sha((HERE / "edit.cpp").read_bytes()), binaries=binaries,
                inputs={p: cases for p in protocol["problems"]})
    write_overlay(HERE, destination, plan, payload)


def write_overlay(study, destination, plan, payload):
    base = json.loads((PAIR / "registration.json").read_bytes())
    protocol = plan["protocol"]
    refs = protocol["reference_repeats_before"] + protocol["reference_repeats_after"]
    alternatives = (len(protocol["factors"]) + 1) * protocol["alternative_repeats"]
    rows = len(protocol["sizes"]) * sum(refs + alternatives * (len(p["solvers"]) - 1)
                                       for p in protocol["problems"].values())
    payload["plan.json"] = encoded(plan)
    with destination.open("xb") as raw, gzip.GzipFile(fileobj=raw, filename="", mtime=0, mode="wb") as gz:
        with tarfile.open(fileobj=gz, mode="w|") as arc:
            for name, data in sorted(payload.items()):
                entry = tarfile.TarInfo(name)
                entry.size = len(data)
                entry.mode = 0o755 if name.startswith("bin/") else 0o644
                arc.addfile(entry, io.BytesIO(data))
    files = {f: base["payload"][f] for f in ("bootstrap.sh", "controller", "guest.py", "guest.sh",
                                               "operator.json", "runtime.squashfs", "verify_durante_observation.py")}
    reg = dict(archive_sha256=sha(destination.read_bytes()), payload={k:sha(v) for k,v in payload.items()},
               base_archive_sha256=base["archive_sha256"], base_files=files, expected_rows={".": rows})
    (study / "plan.json").write_bytes(payload["plan.json"])
    (study / "registration.json").write_bytes(encoded(reg))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("overlay", type=Path)
    p.add_argument("--compiler", default="g++")
    args = p.parse_args()
    build(args.overlay, args.compiler)
