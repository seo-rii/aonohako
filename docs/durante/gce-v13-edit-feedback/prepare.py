"""Attach the registered block diagnostic to the exact public solver and input bytes."""
import argparse
import gzip
import hashlib
import io
import json
from pathlib import Path
import tarfile

HERE = Path(__file__).resolve().parent
PUBLIC = HERE.parent / "gce-v13-edit-envelope"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encoded(obj):
    return (json.dumps(obj, indent=2) + "\n").encode()


def build(diagnostic, public, destination):
    protocol = json.loads((HERE / "protocol.json").read_bytes())
    if sha(diagnostic.read_bytes()) != protocol["source_diagnostic"] or sha(public.read_bytes()) != protocol["source_public"]:
        raise ValueError("different registered archive")
    with tarfile.open(diagnostic) as src, tarfile.open(public) as http:
        plan = json.load(http.extractfile("plan.json"))
        if plan != json.loads((PUBLIC / "plan.json").read_bytes()):
            raise ValueError("different public plan")
        files = {m.name:(src.extractfile(m).read(),m.mode) for m in src
                 if m.name.startswith("dynamorio/") or m.name in ("base_guest.py","guest.py","guest.sh","probe.so","reuse.so")}
        cases = {}
        for size in plan["protocol"]["sizes"]:
            sample = plan["inputs"]["edit-envelope"][str(size)]
            if sample != plan["inputs"]["edit-envelope-slow"][str(size)]:
                raise ValueError("different reference inputs")
            data = sample["stdin"].encode()
            infile = f"inputs/{size}"
            files[infile] = data, 0o644
            for name, elf in plan["binaries"].items():
                binary = http.extractfile("bin/" + name).read()
                key = f"{size}-{name}"
                if sha(binary) != elf:
                    raise ValueError("different public executable")
                files["bin/" + key] = binary, 0o755
                cases[key] = dict(stdin=infile,stdin_sha256=sha(data),expected_sha256=sha(sample["expected_stdout"].encode()),elf_sha256=elf)
        clients = {name:sha(files[name][0]) for name in ("probe.so","reuse.so")}
        registration = dict(protocol=protocol, cases=cases, clients=clients, public_registration_sha256=sha((PUBLIC/"registration.json").read_bytes()))
        frozen = encoded(registration)
        files["plan.json"] = frozen, 0o644
    with destination.open("xb") as f, gzip.GzipFile(fileobj=f, filename="", mode="wb", mtime=0) as gz:
        with tarfile.open(fileobj=gz, mode="w|") as t:
            for name,(data,mode) in sorted(files.items()):
                item = tarfile.TarInfo(name)
                item.size, item.mode = len(data), mode
                t.addfile(item, io.BytesIO(data))
    (HERE/"frozen.json").write_bytes(frozen)
    (HERE/"registration.json").write_bytes(encoded(dict(payload={n:sha(v[0]) for n,v in sorted(files.items())},
                                  archive_sha256=sha(destination.read_bytes()), expected_rows={".":len(cases)*len(protocol["rounds"])})))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("diagnostic","public","destination"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    build(args.diagnostic, args.public, args.destination)
