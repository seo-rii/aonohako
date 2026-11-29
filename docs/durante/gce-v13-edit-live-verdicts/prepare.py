"""Reproduce the live limits exactly and add three separately compiled submissions."""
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
LIVE = HERE.parent / "gce-v13-edit-live"
EDIT = HERE.parent / "gce-v13-edit-memory"
LIVE_REG = "a4dccfdab2eb22f00ef2fa7f3f7b3f7066235647f6b6d5b7e2fa270a0be6020d"
EDIT_OVERLAY = "9a009e8c13eea7e53c657ca9c96b034d01da10e91d264d7ca2ed118e56b08e57"
DEFINES = {"checked-both":"CHECK_BOTH", "computed-wrong":"COMPUTED_WRONG", "immediate-wrong":"IMMEDIATE_WRONG"}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encode(data):
    return (json.dumps(data, indent=2) + "\n").encode()


def build(edit_overlay, destination, compiler):
    if sha((LIVE/"registration.json").read_bytes()) != LIVE_REG or sha(edit_overlay.read_bytes()) != EDIT_OVERLAY:
        raise ValueError("original registration or edit overlay changed")
    base = json.loads((LIVE/"registration.json").read_bytes())
    for name in ("plan.json","panel.py"):
        if sha((LIVE/name).read_bytes()) != base["payload"][name]:
            raise ValueError("original live trial changed")
    old = json.loads((LIVE/"plan.json").read_bytes())
    proto = json.loads((HERE/"protocol.json").read_bytes())
    for k in ("factors","nominal_wall_ms","nominal_memory_mb","output_bytes","raw_limits","repetitions"):
        if proto[k] != old["protocol"][k]:
            raise ValueError("different limits or repetitions")
    plan = {k:old[k] for k in ("lower","upper","baseline_per_cell","policy","binding","historical_sha256","runtime","controller","inputs","flags")}
    plan.update(protocol=proto, source_sha256=sha((HERE/"solvers.cpp").read_bytes()), parent_registration=LIVE_REG,
                compiler=subprocess.check_output([compiler, "-dumpfullversion"], text=True).strip())
    with tarfile.open(edit_overlay) as arc:
        existing = arc.extractfile("bin/antidiagonal").read()
    if sha(existing) != json.loads((EDIT/"registration.json").read_bytes())["payload"]["bin/antidiagonal"]:
        raise ValueError("different antidiagonal solver")
    bins = {"antidiagonal":existing}
    with tempfile.TemporaryDirectory() as temp:
        for name, macro in DEFINES.items():
            exe = Path(temp)/name
            subprocess.run([compiler,*old["flags"],"-D"+macro,HERE/"solvers.cpp","-o",exe],check=True)
            for example in [*plan["inputs"].values(),dict(stdin="\n\n",expected_stdout="0\n"),
                            dict(stdin="a\nbb\n",expected_stdout="2\n")]:
                truth = int(example["expected_stdout"])
                expected = truth if name=="checked-both" else truth+1 if name=="computed-wrong" else -1
                if subprocess.check_output([exe],input=example["stdin"].encode(),timeout=20)!=f"{expected}\n".encode():
                    raise ValueError("solver output differs from its registered role")
            bins[name] = exe.read_bytes()
    plan["binaries"]={name:sha(elf) for name,elf in bins.items()}
    payload={"bin/"+name:elf for name,elf in bins.items()}
    payload.update({k:(HERE/k).read_bytes() for k in ("guest.py","verdict.py")}, **{"panel.py":(LIVE/"panel.py").read_bytes(),"plan.json":encode(plan)})
    with destination.open("xb") as raw, gzip.GzipFile(fileobj=raw,filename="",mode="wb",mtime=0) as gz, tarfile.open(fileobj=gz,mode="w|") as tar:
        for name,data in sorted(payload.items()):
            entry=tarfile.TarInfo(name)
            entry.size,entry.mode=len(data),(0o755 if name.startswith("bin/") else 0o644)
            tar.addfile(entry,io.BytesIO(data))
    rows=len(proto["solvers"])*len(plan["inputs"])*len(proto["factors"])*proto["repetitions"]
    reg=dict(archive_sha256=sha(destination.read_bytes()),payload={k:sha(v) for k,v in payload.items()},
             base_archive_sha256=base["base_archive_sha256"],base_files=base["base_files"],expected_rows={".":rows})
    (HERE/"plan.json").write_bytes(payload["plan.json"])
    (HERE/"registration.json").write_bytes(encode(reg))


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("original_edit_overlay",type=Path)
    p.add_argument("destination",type=Path)
    p.add_argument("--compiler",default="g++")
    a=p.parse_args()
    build(a.original_edit_overlay,a.destination,a.compiler)
