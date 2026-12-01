"""Reproduce the frozen workload archive and probe-first schedules for the fleet study."""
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

from new_cases import managed_inputs, native_inputs
HERE = Path(__file__).resolve().parent
PREVIOUS = HERE.parent/"cloud-run-global-probes"
sys.path.append(str(PREVIOUS))
from prepare import digest, encoded, order_for, seal_cases


def build(previous_archive, output):
    old = json.loads((PREVIOUS/"registration.json").read_bytes())
    if digest(previous_archive) != old["payload_sha256"]:
        raise ValueError("different probe archive")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        managed = root/"managed"
        with tarfile.open(previous_archive) as src:
            for member in src:
                path = Path(member.name)
                if not member.isfile() or path.is_absolute() or ".." in path.parts:
                    raise ValueError("unexpected previous archive member")
                dest = managed / path
                dest.parent.mkdir(exist_ok=True, parents=True)
                with dest.open("xb") as out:
                    shutil.copyfileobj(src.extractfile(member), out)
        old_rows = {r["case"]: r for r in old["cases"]}
        controls = [old_rows[k] for k in old["control_keys"]]
        hold = managed/"holdout"
        targets = []
        (hold/"panel.json").unlink()
        for problem, scale, data, answer in managed_inputs():
            path = f"inputs/{problem}-{scale}.in"
            (hold/path).write_bytes(data)
            for lang in ("jvm","beam","pypy","js"):
                key = f"{lang}-{problem}-{scale}"
                old_row = old_rows[key]
                if sha256(data).hexdigest() == old_row["input_sha256"]:
                    raise ValueError("reused holdout input")
                targets.append(dict(old_row,case=f"fresh-{key}",input=path,input_sha256=sha256(data).hexdigest(),
                                    expected_stdout=answer,stdout_sha256=sha256(answer.encode()).hexdigest()))
        groups = dict(controls=digest(managed/"controls/panel.json"),holdout=seal_cases(hold,targets))
        (managed/"panel.json").write_bytes(encoded(dict(cases=controls+targets,subpanels=groups)))
        native = root/"native"
        native.mkdir()
        for f in ("native.cpp","native.py"):
            shutil.copyfile(HERE/f,native/f)
        subprocess.run(["g++","-std=c++17","-O2","-static","-o",native/"program",native/"native.cpp"],check=True)
        for problem, scale, data, answer in native_inputs():
            path = f"native/{problem}-{scale}.in"
            (root/path).write_bytes(data)
            for lang, file in (("cpp","program"),("cpython","native.py")):
                targets.append(dict(case=f"fresh-{lang}-{problem}-{scale}",language=lang,problem=problem,scale=scale,
                                    input=path,input_sha256=sha256(data).hexdigest(),expected_stdout=answer,
                                    stdout_sha256=sha256(answer.encode()).hexdigest(),program_sha256=digest(native/file)))
        for f in ("native_guest.py","managed_guest.py"):
            shutil.copyfile(managed/f,root/f)
        shutil.copyfile(managed/"guest.py",root/"probe_guest.py")
        shutil.copyfile(HERE/"guest.py",root/"guest.py")
        cases = controls+targets
        files = {str(f.relative_to(root)):digest(f) for f in sorted(native.iterdir())}
        (root/"panel.json").write_bytes(encoded(dict(cases=cases,files=files,managed_panel_sha256=digest(managed/"panel.json"))))
        with output.open("wb") as f, gzip.GzipFile(fileobj=f,mode="wb",filename="",mtime=0) as gz:
            with tarfile.open(fileobj=gz,mode="w") as tar:
                for path in sorted(root.rglob("*")):
                    if path.is_file():
                        info=tarfile.TarInfo(str(path.relative_to(root)))
                        info.size=path.stat().st_size
                        info.mode=0o755 if path==native/"program" else 0o644
                        with path.open("rb") as part:
                            tar.addfile(info,part)
        orders={}
        for p in ["gce",*(f"h{i}" for i in range(12))]:
            orders[p]=[r for label, group in (("controls",controls),("holdout",targets))
                       for r in order_for("fleet-v1/"+label+"/"+p,[c["case"] for c in group])
                       if r[1] < (7 if p=="gce" else 3)]
        return dict(old,cases=cases,control_keys=[r["case"] for r in controls],
                    holdout_keys=[r["case"] for r in targets],orders=orders,
                    panel_sha256=digest(root/"panel.json"),payload_sha256=digest(output))


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("previous_archive",type=Path)
    cli.add_argument("output",type=Path)
    cli.add_argument("registration",type=Path)
    args=cli.parse_args()
    args.registration.write_bytes(encoded(build(args.previous_archive,args.output)))
