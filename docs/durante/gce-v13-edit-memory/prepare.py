"""Reuse the four registered edit-distance ELF files and compile the narrow full-table solver."""
import argparse
import json
from pathlib import Path
import runpy
import subprocess
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / "gce-v13-edit-distance"
src = runpy.run_path(str(SOURCE / "prepare.py"))
sha = src["sha"]


def inputs(p):
    out = {}
    for n in p["sizes"]:
        spec = p["strings"][str(n)]
        a = src["text"](n, spec["seed_first"], spec["alphabet"])
        b = src["text"](spec["second"], spec["seed_second"], spec["alphabet"])
        out[str(n)] = dict(stdin=f"{a}\n{b}\n", expected_stdout=f"{src['bit_distance'](a,b)}\n")
    return out


def build(source_overlay, output, compiler):
    origin = json.loads((SOURCE / "registration.json").read_bytes())
    prior = json.loads((SOURCE / "plan.json").read_bytes())
    if sha(source_overlay.read_bytes()) != origin["archive_sha256"]:
        raise ValueError("unexpected original solver overlay")
    with tarfile.open(source_overlay) as t:
        payload = {"bin/" + s: t.extractfile("bin/" + s).read() for s in prior["binaries"]}
    binaries = {s:sha(payload["bin/" + s]) for s in prior["binaries"]}
    if binaries != prior["binaries"]:
        raise ValueError("original solver changed")
    p = json.loads((HERE / "protocol.json").read_bytes())
    data = inputs(p)
    with tempfile.TemporaryDirectory() as temp:
        exe = Path(temp) / "full16"
        subprocess.run([compiler, *src["FLAGS"], HERE / "narrow_table.cpp", "-o", exe], check=True)
        checks = list(data.values()) + [dict(stdin="kitten\nsitting\n", expected_stdout="3\n"),
                    dict(stdin="x"*65535+"\n\n", expected_stdout="65535\n"),
                    dict(stdin="\n"+"x"*65536+"\n", expected_stdout="65536\n")]
        for case in checks:
            if subprocess.check_output([exe], input=case["stdin"].encode()) != case["expected_stdout"].encode():
                raise ValueError("narrow implementation disagrees with oracle")
        payload["bin/full16"] = exe.read_bytes()
    binaries["full16"] = sha(payload["bin/full16"])
    plan = dict(protocol=p, runtime=prior["runtime"], controller=prior["controller"], binaries=binaries,
                source_sha256=sha((HERE/"narrow_table.cpp").read_bytes()),
                compiler=subprocess.check_output([compiler, "-dumpfullversion"], text=True).strip(),
                flags=src["FLAGS"], inputs={"edit-memory": data}, original_overlay=origin["archive_sha256"])
    src["write_overlay"](HERE, output, plan, payload)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_overlay", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--compiler", default="g++")
    args = parser.parse_args()
    build(args.source_overlay, args.output, args.compiler)
