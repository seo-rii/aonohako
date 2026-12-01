"""Seal fixtures and compiled managed-runtime submissions and publish host schedules."""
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
COMMON = HERE.parent / "cloud-run-common-clock"
sys.path.insert(0, str(COMMON))
from register import BASE_IMAGE, encoded, order_for
from corpus import generate_panel

TARGETS = {"jvm": "bin/Main.class", "beam": "bin/vm_suite.beam",
           "pypy": "src/solve.py", "js": "src/solve.js"}
LABELS = ["AMD EPYC 9B14", "Intel(R) Xeon(R) CPU @ 2.20GHz", "Intel(R) Xeon(R) Platinum 8481C CPU @ 2.70GHz"]


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def build(archive, beam):
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        for directory in ("bin", "src"):
            (root / directory).mkdir()
        fixtures = generate_panel(root / "inputs")
        shutil.copyfile(beam, root / TARGETS["beam"])
        for file in ("Main.java", "vm_suite.erl", "solve.js", "solve.py"):
            shutil.copyfile(HERE / file, root / "src" / file)
        subprocess.run(["javac", "--release", "17", "-g:none", "-d", str(root / "bin"), str(root / "src/Main.java")], check=True)
        shutil.copyfile(COMMON / "guest.py", root / "native_guest.py")
        shutil.copyfile(HERE / "guest.py", root / "guest.py")
        files = {str(f.relative_to(root)): digest(f) for f in sorted(root.rglob("*")) if f.is_file()}
        cases = []
        for fixture in fixtures:
            for language, target in TARGETS.items():
                cases.append(dict(case=f"{language}-{fixture['id']}", language=language, problem=fixture["problem"],
                                  scale=fixture["scale"], input="inputs/" + fixture["input"],
                                  input_sha256=fixture["input_sha256"], program_sha256=files[target],
                                  expected_stdout=fixture["expected"],
                                  stdout_sha256=sha256(fixture["expected"].encode()).hexdigest()))
        (root / "panel.json").write_bytes(encoded(dict(cases=cases, files=files)))
        with archive.open("wb") as f, gzip.GzipFile(fileobj=f, filename="", mode="wb", mtime=0) as gz:
            with tarfile.open(fileobj=gz, mode="w") as tar:
                for path in sorted(root.rglob("*")):
                    if path.is_file():
                        info = tarfile.TarInfo(str(path.relative_to(root)))
                        info.size = path.stat().st_size
                        with path.open("rb") as contents:
                            tar.addfile(info, contents)
        return cases, digest(root / "panel.json")


def register(archive, runtime, beam):
    cases, panel_digest = build(archive, beam)
    keys = [row["case"] for row in cases]
    phases = [f"h{i}" for i in range(12)] + ["gce"]
    orders = {p: [r for r in order_for(p, keys) if r[1] < (7 if p == "gce" else 3)] for p in phases}
    return dict(image=BASE_IMAGE, region="asia-northeast3", generation=2, cpu=1, concurrency=1,
                required_cpu_models=LABELS, batch_size=3, max_placements=12, cases=cases, orders=orders,
                payload_sha256=digest(archive), panel_sha256=panel_digest, runtime_bundle_sha256=digest(runtime))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("archive", "runtime", "beam", "registration"):
        cli.add_argument(name, type=Path)
    args = cli.parse_args()
    args.registration.write_bytes(encoded(register(args.archive, args.runtime, args.beam)))
