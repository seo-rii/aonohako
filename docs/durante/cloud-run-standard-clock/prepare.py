"""Freeze a new joint runtime and IOI trial using two previously registered panels."""
import argparse
import gzip
from hashlib import sha256
import io
import json
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
PAGES = HERE.parent / "cloud-run-page-clock"
DREAM = HERE.parent / "managed-dreaming"
sys.path.insert(0, str(DREAM))
from panel import manifest, payloads, PROGRAMS
PAGE_SHA = "298cc709ffe6f76ab3ed359719b026bb77665a8692b0bf07d46385ae3078f8a3"
DREAM_SHA = "2b6e37e288a77aa344b4aa25507b7341dc243201c65b61bbe7a679e04e24ac6d"


def digest(data):
    return sha256(data).hexdigest()


def encoded(obj):
    return (json.dumps(obj, indent=2, sort_keys=True) + "\n").encode()


def add(tar, name, data):
    entry = tarfile.TarInfo(name)
    entry.size = len(data)
    tar.addfile(entry, io.BytesIO(data))


def compile_dreaming(archive, javac, erl):
    with tempfile.TemporaryDirectory() as folder:
        build = Path(folder)
        subprocess.run([javac, "--release", "17", "-g:none", "-d", build, DREAM / "Main.java"], check=True)
        expr = ('[D]=init:get_plain_arguments(),case compile:file("dreaming.erl",[deterministic,no_debug_info,'
                'report,{outdir,D}]) of {ok,dreaming}->halt(0);_->halt(1) end.')
        subprocess.run([erl, "+S", "1:1", "+SDcpu", "1", "+SDio", "1", "-noshell", "-eval", expr, "-extra", build],
                       cwd=DREAM, check=True)
        with archive.open("wb") as out, gzip.GzipFile(filename="", mode="wb", fileobj=out, mtime=0) as gz:
            with tarfile.open(mode="w", fileobj=gz) as tar:
                for file in sorted(build.iterdir()):
                    add(tar, file.name, file.read_bytes())


def schedule(keys, phase, repeats):
    for rep in range(repeats):
        for position, key in enumerate(sorted(keys, key=lambda k: sha256(f"standard/{phase}/{rep}/{k}".encode()).digest())):
            for mode in (("default", "off") if (position + rep) % 2 == 0 else ("off", "default")):
                yield key, rep, mode


def build(previous, binaries, archive, output):
    page_data = (PAGES / "registration.json").read_bytes()
    dream_data = (DREAM / "registration.json").read_bytes()
    if digest(page_data) != PAGE_SHA or digest(dream_data) != DREAM_SHA:
        raise ValueError("different parent registration")
    reg = json.loads(page_data)
    if digest(previous.read_bytes()) != reg["payload_sha256"]:
        raise ValueError("different paired page-policy archive")
    cases = list(payloads())
    if json.loads(dream_data) != manifest(cases):
        raise ValueError("different Dreaming programs or inputs")
    files = {"src/" + name: (DREAM / name).read_bytes() for name in PROGRAMS.values()}
    with tarfile.open(binaries) as tar:
        for member in tar:
            if not member.isfile() or "/" in member.name or not member.name.endswith((".beam", ".class")):
                raise ValueError("unexpected Dreaming binary archive member")
            files["bin/" + member.name] = tar.extractfile(member).read()
    for name, raw, answer in cases:
        if name in ("long-path", "many-trees"):
            files[name + ".in"], files[name + ".out"] = raw, answer
    programs = dict(beam="bin/dreaming.beam", jvm="bin/Main.class", pypy="src/solve.py", js="src/solve.js")
    new = []
    for row in json.loads(dream_data)["targets"]:
        if row["input"] in files:
            program = programs[row["language"]]
            new.append(dict(case=row["case"], input=row["input"], expected=row["expected"], runtime=row["language"],
                            program=program, program_sha256=digest(files[program]), input_sha256=row["input_sha256"],
                            stdout_sha256=row["stdout_sha256"], source_sha256=row["program_sha256"]))
    if len(new) != 8:
        raise ValueError("expected eight new targets")
    dream_manifest = encoded(dict(files={k: digest(v) for k, v in sorted(files.items())}, targets=new))
    files["manifest.json"] = dream_manifest
    targets = reg["targets"] + new
    orders = {}
    for phase in ("h0", "h1", "h2", "h3", "h4", "gce"):
        reps = 7 if phase == "gce" else 3
        orders[phase] = list(schedule(reg["controls"], phase, reps)) + list(schedule([r["case"] for r in targets], phase, reps))
    trial = encoded(dict(orders=orders, page_registration_sha256=PAGE_SHA, dreaming_registration_sha256=DREAM_SHA))
    guest = (HERE / "guest.py").read_bytes()
    with tarfile.open(previous) as old, archive.open("wb") as out, gzip.GzipFile(filename="", mode="wb", fileobj=out, mtime=0) as gz:
        with tarfile.open(mode="w", fileobj=gz) as tar:
            for member in old:
                if member.name == "trial.json":
                    continue
                source = old.extractfile(member)
                if member.name == "guest.py":
                    member.name = "page_guest.py"
                tar.addfile(member, source)
            for name, data in sorted(files.items()):
                add(tar, "dreaming/" + name, data)
            add(tar, "guest.py", guest)
            add(tar, "trial.json", trial)
    reg.update(orders=orders, targets=targets, previous_targets=[r["case"] for r in reg["targets"]],
               unseen_targets=[r["case"] for r in new], page_registration_sha256=PAGE_SHA, dreaming_registration_sha256=DREAM_SHA,
               dreaming_binaries_sha256=digest(binaries.read_bytes()), dreaming_manifest_sha256=digest(dream_manifest),
               page_guest_sha256=reg["guest_sha256"], guest_sha256=digest(guest), trial_sha256=digest(trial),
               payload_sha256=digest(archive.read_bytes()))
    output.write_bytes(encoded(reg))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="command", required=True)
    compile_cmd = sub.add_parser("compile")
    compile_cmd.add_argument("binaries", type=Path)
    compile_cmd.add_argument("--javac", default="javac")
    compile_cmd.add_argument("--erl", default="erl")
    build_cmd = sub.add_parser("build")
    for name in ("previous", "binaries", "archive", "registration"):
        build_cmd.add_argument(name, type=Path)
    args = cli.parse_args()
    if args.command == "compile":
        compile_dreaming(args.binaries, args.javac, args.erl)
    else:
        build(args.previous, args.binaries, args.archive, args.registration)
