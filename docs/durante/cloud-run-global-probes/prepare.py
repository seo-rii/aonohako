"""Enroll the public reference probes and independent contest submissions."""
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

from holdout import inputs

HERE = Path(__file__).resolve().parent
MANAGED = HERE.parent / "cloud-run-managed-clock"
COMMON = HERE.parent / "cloud-run-common-clock"
sys.path.append(str(COMMON))
from register import BASE_IMAGE, encoded, order_for

TARGETS = {"jvm":"bin/Main.class", "beam":"bin/vm_suite.beam", "pypy":"src/solve.py", "js":"src/solve.js"}


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def seal_cases(root, cases):
    files = {str(p.relative_to(root)): digest(p) for p in sorted(root.rglob("*")) if p.is_file()}
    (root/"panel.json").write_bytes(encoded(dict(files=files, cases=cases)))
    return digest(root/"panel.json")


def assemble(control_archive, runtime, erl, archive):
    previous = json.loads((MANAGED/"registration.json").read_bytes())
    if digest(control_archive) != previous["payload_sha256"] or digest(runtime) != previous["runtime_bundle_sha256"]:
        raise ValueError("incorrect original control or runtime bundle")
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        ctrl, hold = root/"controls", root/"holdout"
        controls = [r for r in previous["cases"] if r["problem"] in ("rank", "walk")]
        with tarfile.open(control_archive) as src:
            names = {r["input"] for r in controls}
            for member in src:
                if member.isfile() and (member.name in names or member.name.startswith(("bin/", "src/"))):
                    dest = ctrl/member.name
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_bytes(src.extractfile(member).read())

        for sub in (ctrl, hold):
            sub.mkdir(exist_ok=True)
            shutil.copyfile(COMMON/"guest.py", sub/"native_guest.py")
        for sub in ("src", "bin", "inputs"):
            (hold/sub).mkdir()
        for f in ("solve.py","solve.js","Main.java","vm_suite.erl"):
            shutil.copyfile(HERE/f, hold/"src"/f)
        subprocess.run(["javac","--release","17","-g:none","-d",hold/"bin",hold/"src/Main.java"],check=True)
        erl_compile = ('case compile:file("vm_suite.erl",[deterministic,report,{outdir,hd(init:get_plain_arguments())}]) '
                       'of {ok,vm_suite}->halt(0);_->halt(1) end.')
        subprocess.run([erl, "+S","1:1","+SDcpu","1","+SDio","1","-noshell","-eval",erl_compile,
                        "-extra",hold/"bin"],cwd=hold/"src",check=True)
        holdouts = []
        for problem, scale, data, answer in inputs():
            name = f"{problem}-{scale}"
            path = f"inputs/{name}.in"
            (hold/path).write_bytes(data)
            for lang, target in TARGETS.items():
                holdouts.append(dict(case=f"{lang}-{name}", problem=problem, scale=scale, language=lang,
                                     input=path, expected_stdout=answer, program_sha256=digest(hold/target),
                                     input_sha256=sha256(data).hexdigest(), stdout_sha256=sha256(answer.encode()).hexdigest()))
        subpanels = dict(controls=seal_cases(ctrl, controls), holdout=seal_cases(hold, holdouts))
        cases = controls + holdouts
        (root/"panel.json").write_bytes(encoded(dict(cases=cases, subpanels=subpanels)))
        for source, name in ((COMMON/"guest.py","native_guest.py"), (MANAGED/"guest.py","managed_guest.py"),
                             (HERE/"guest.py","guest.py")):
            shutil.copyfile(source, root/name)
        with archive.open("wb") as f, gzip.GzipFile(fileobj=f, filename="", mode="wb", mtime=0) as gz:
            with tarfile.open(fileobj=gz, mode="w") as tar:
                for path in sorted(root.rglob("*")):
                    if path.is_file():
                        info = tarfile.TarInfo(str(path.relative_to(root)))
                        info.size = path.stat().st_size
                        with path.open("rb") as src:
                            tar.addfile(info, src)
        phases = [f"h{i}" for i in range(12)] + ["gce"]
        # Calibrate before judging the blind submissions, with a new interleaving
        # seed for each independent host and distinct probe and holdout rounds.
        schedules = {}
        for p in phases:
            reps = 7 if p == "gce" else 3
            schedules[p] = [row for stage, rows in (("controls",controls),("holdout",holdouts))
                            for row in order_for("global-v1/"+stage+"/"+p, [c["case"] for c in rows]) if row[1]<reps]
        return dict(image=BASE_IMAGE, region="asia-northeast3", cpu=1, concurrency=1, generation=2,
                    payload_sha256=digest(archive), panel_sha256=digest(root/"panel.json"), cases=cases,
                    control_keys=[r["case"] for r in controls], holdout_keys=[r["case"] for r in holdouts],
                    orders=schedules, runtime_bundle_sha256=digest(runtime))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("controls","runtime","erl","archive","registration"):
        cli.add_argument(name,type=Path)
    a = cli.parse_args()
    a.registration.write_bytes(encoded(assemble(a.controls,a.runtime,a.erl,a.archive)))
