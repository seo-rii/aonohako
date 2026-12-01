"""Compile the fixed programs and seal one archive used identically on GCE and Cloud Run."""
import argparse
import gzip
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
DOCS = HERE.parent
SUITE = DOCS / "managed-algorithms"
sys.path.insert(0, str(SUITE))
from panel import registered


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def encoded(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode()


def build(erl, archive):
    manifest, cases = registered()
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        for directory in ("bin", "src", "inputs"):
            (root / directory).mkdir()
        shutil.copyfile(HERE / "guest.py", root / "guest.py")
        shutil.copyfile(DOCS / "cloud-run-common-clock/guest.py", root / "native_guest.py")
        shutil.copyfile(DOCS / "cloud-run-managed-clock/guest.py", root / "managed_guest.py")
        for program in manifest["programs"].values():
            source = program["source"]
            shutil.copyfile(SUITE / source, root / "src" / source)
        subprocess.run(["javac", "--release", "17", "-g:none", "-d", root/"bin", root/"src/Main.java"], check=True)
        compile_beam = ('[Dir] = init:get_plain_arguments(), case compile:file("managed_panel.erl", '
                        '[deterministic, report, {outdir, Dir}]) of {ok, managed_panel} -> halt(0); _ -> halt(1) end.')
        subprocess.run([erl, "+S", "1:1", "+A", "1", "-noshell", "-eval", compile_beam, "-extra", root/"bin"],
                       check=True, cwd=root/"src")
        for problem, size, input_bytes, expected in cases:
            (root / f"inputs/{problem}-{size}.in").write_bytes(input_bytes)
            (root / f"inputs/{problem}-{size}.out").write_bytes(expected)
        binaries = {"jvm":"bin/Main.class", "beam":"bin/managed_panel.beam", "pypy":"src/solve.py", "js":"src/solve.js"}
        entries = [dict(t, input="inputs/"+t["input"], expected="inputs/"+t["expected"],
                        program_sha256=digest(root/binaries[t["language"]])) for t in manifest["targets"]]
        files = {str(p.relative_to(root)):digest(p) for p in sorted(root.rglob("*")) if p.is_file()}
        (root/"panel.json").write_bytes(encoded(dict(cases=entries, files=files)))
        with archive.open("wb") as out, gzip.GzipFile(filename="", mode="wb", fileobj=out, mtime=0) as gz:
            with tarfile.open(mode="w", fileobj=gz) as tar:
                for name in sorted([*files, "panel.json"]):
                    p = root/name
                    info = tarfile.TarInfo(name)
                    info.size = p.stat().st_size
                    with p.open("rb") as f:
                        tar.addfile(info, f)
        identity = json.loads((DOCS/"cloud-run-probe-fleets/evidence/gce/identity.json").read_bytes())
        return dict(cases=entries, image="asia.gcr.io/hancomac/aonohako-jungol@sha256:"
                    "4300ef9276d94a8fd549e8720c6e47f950829dd8c661bd5a6c51082de3a57f77",
                    panel_archive_sha256=digest(archive), panel_sha256=digest(root/"panel.json"),
                    guest_sha256=digest(root/"guest.py"),
                    bootstrap_sha256=digest(DOCS/"cloud-run-common-clock/bootstrap.py"),
                    runtime_bootstrap_sha256=digest(DOCS/"cloud-run-managed-clock/runtime_bootstrap.py"),
                    runtime_bundle_sha256="42fd43f4f2370c208ef4d664401b8ba763b1f166a091b7b38c7b0e2c2ac68873",
                    runtime_sha256={k:identity["runtime_sha256"][k] for k in binaries},
                    runtime_versions={k:identity["runtime_versions"][k] for k in binaries},
                    fixed_scale=[183855269,261566250], cpu_model="AMD EPYC 7B13", cloud_repetitions=3,
                    gce_repetitions=7, enrollment_batch=3, max_placements=12, target_fraction=[3,10])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--erl", default="erl")
    cli.add_argument("--archive", required=True, type=Path)
    cli.add_argument("--registration", required=True, type=Path)
    args = cli.parse_args()
    args.registration.write_bytes(encoded(build(args.erl, args.archive)))
