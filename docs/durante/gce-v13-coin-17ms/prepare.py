"""Restrict the registered live coin guest to one exact ELF, input and four deadlines."""
import argparse
import gzip
from hashlib import sha256
import io
import json
from pathlib import Path
import tarfile

HERE = Path(__file__).resolve().parent
COIN = HERE.parent/"gce-v13-coin-live"
PARENT_REG = "796a4b2e0b035829db291ae0c156e54cdfd3dd05e1a361a2ce8d586009c04f94"


def sha(data):
    return sha256(data).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def encode(obj):
    return (json.dumps(obj,indent=2)+"\n").encode()


def restricted():
    if sha((COIN/"registration.json").read_bytes())!=PARENT_REG:
        raise ValueError("different source registration")
    parent, registered = read(COIN/"plan.json"), read(COIN/"registration.json")
    if sha((COIN/"plan.json").read_bytes())!=registered["payload"]["plan.json"]:
        raise ValueError("different source plan")
    proto = read(HERE/"protocol.json")
    if any(proto[k]!=parent["protocol"][k] for k in ("problem_id","raw_limits","nominal_memory_mb","nominal_wall_ms","output_bytes")):
        raise ValueError("different public resource limits")
    target = proto["target"]
    solver, = proto["solvers"]
    data = dict(parent["inputs"][target],limits_ms=proto["limits_ms"])
    return dict(protocol=proto,inputs={target:data},binaries={solver:parent["binaries"][solver]},
                parent_registration=PARENT_REG,**{k:parent[k] for k in ("upper","lower","binding","policy","runtime","controller")})


def build(source, destination):
    parent = read(COIN/"registration.json")
    if sha(source.read_bytes())!=parent["archive_sha256"]:
        raise ValueError("unexpected coin guest overlay")
    plan = restricted()
    payload = {"plan.json":encode(plan)}
    with tarfile.open(source) as src:
        for key in ["guest.py","panel.py","coin_panel.py",*("bin/"+s for s in plan["binaries"])]:
            data = src.extractfile(key).read()
            if sha(data)!=parent["payload"][key]:
                raise ValueError("different source executable")
            payload[key] = data
    with destination.open("xb") as raw, gzip.GzipFile(fileobj=raw,mode="wb",filename="",mtime=0) as gz, tarfile.open(fileobj=gz,mode="w|") as out:
        for key,data in sorted(payload.items()):
            info=tarfile.TarInfo(key); info.size=len(data); info.mode=0o755 if key.startswith("bin/") else 0o644
            out.addfile(info,io.BytesIO(data))
    (HERE/"plan.json").write_bytes(payload["plan.json"])
    (HERE/"registration.json").write_bytes(encode(dict(archive_sha256=sha(destination.read_bytes()),payload={k:sha(v) for k,v in payload.items()},
        base_archive_sha256=parent["base_archive_sha256"],base_files=parent["base_files"],expected_rows={".":28})))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("source",type=Path)
    p.add_argument("destination",type=Path)
    a=p.parse_args()
    build(a.source,a.destination)
