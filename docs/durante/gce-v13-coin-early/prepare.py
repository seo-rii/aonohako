"""Register a paired, two-price coin guest using previously fitted models and fresh inputs."""
import argparse
from collections import Counter, defaultdict
from fractions import Fraction
import gzip
import hashlib
import io
import json
from pathlib import Path
import runpy
import sys
import tarfile

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent/"gce-v13-coin-live"
DISCOUNT = HERE.parent/"gce-v13-coin-discount"
LIVE = HERE.parent/"gce-v13-edit-live"
sys.path.append(str(HERE.parents[2]/"scripts"))
from verify_durante_native_boundaries import model_binding

PARENT = "7abff4339c1dbd171f1eaf98cb7921cc77a00aff7ddca2df70424358a5d79a42"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def encode(obj):
    return (json.dumps(obj,indent=2)+"\n").encode()


def choose(groups):
    return sorted(k for k,v in groups.items() if v["fallback"] and not v["timed_out"])


def plan():
    proto, old = read(HERE/"protocol.json"), read(SOURCE/"plan.json")
    parent, reg = read(DISCOUNT/"plan.json"), read(DISCOUNT/"registration.json")
    if sha((DISCOUNT/"registration.json").read_bytes())!=PARENT or sha((DISCOUNT/"plan.json").read_bytes())!=reg["payload"]["plan.json"]:
        raise ValueError("different corrected clock source")
    if any(old["protocol"][k]!=proto[k] for k in ("problem_id","solvers","factors","raw_limits","nominal_wall_ms","nominal_memory_mb","output_bytes")):
        raise ValueError("different public limits, arms or factors")
    original = SOURCE/"evidence/primary.tar.gz"
    training = sha(original.read_bytes())
    if training != read(SOURCE/"evidence/infrastructure.json")["primary"]["raw_sha256"]:
        raise ValueError("different selection data")
    groups=defaultdict(Counter)
    with tarfile.open(original) as src:
        for row in map(json.loads,src.extractfile("output/trials.jsonl")):
            _,size,_,limit = row["cell"]
            if limit==old["protocol"]["ample_ms"]:
                continue
            factor=proto["factors"][old["inputs"][size]["limits_ms"].index(limit)]
            groups[factor][row["route"]] += 1
    if set(groups)!=set(proto["factors"]) or any(sum(v.values())!=24 for v in groups.values()):
        raise ValueError("incomplete historical factors")
    prices = Fraction(parent["upper"])
    upper = dict(parent["policy"],model_id="coin-early-upper",reference_id="coin-reuse-ample-upper",
                 instruction_ns_numerator=prices.numerator,rep_byte_ns_numerator=prices.numerator,ns_denominator=prices.denominator)
    oracle = runpy.run_path(str(SOURCE/"prepare.py"))["minimum_coins"]
    reference = Fraction(old["reference_ns_per_target"])
    inputs={}
    for target,coins in proto["inputs"]:
        limits=[-(-Fraction(f)*reference*target//1_000_000) for f in proto["factors"]]
        if str(target) in old["inputs"] or len(set(limits))!=len(limits):
            raise ValueError("grid inputs must be new with unique deadlines")
        inputs[str(target)]=dict(stdin=f"{target} {len(coins)}\n"+" ".join(map(str,coins))+"\n",
            expected_stdout=f"{oracle(target,coins)}\n",limits_ms=limits,grid_ms=limits)
    focus = proto["target"]
    inputs[focus]=dict(old["inputs"][focus],limits_ms=proto["target_ms"],grid_ms=[])
    return dict(protocol=proto,inputs=inputs,early_factors=choose(groups),training_routes=groups,training_sha256=training,
        upper_policy=upper,upper_binding=model_binding(upper,parent["runtime_options_id"]),**{k:parent[k] for k in
        ("binaries","policy","binding","lower","upper","runtime","controller","runtime_options_id")})


def build(path,dest):
    parent=read(DISCOUNT/"registration.json")
    if sha(path.read_bytes())!=parent["archive_sha256"]:
        raise ValueError("different registered discount guest")
    frozen=plan()
    payload={"plan.json":encode(frozen),"cutoff.py":(HERE/"cutoff.py").read_bytes(),
             "discount_schedule.py":(DISCOUNT/"cutoff.py").read_bytes()}
    if sha(payload["discount_schedule.py"])!=parent["payload"]["cutoff.py"]:
        raise ValueError("different paired schedule")
    with tarfile.open(path) as src:
        for k in ["guest.py","panel.py","coin_panel.py",*("bin/"+s for s in frozen["binaries"])]:
            blob=src.extractfile(k).read()
            if sha(blob)!=parent["payload"][k]:raise ValueError("different registered guest member")
            payload[k]=blob
    with dest.open("xb") as raw, gzip.GzipFile(fileobj=raw,filename="",mtime=0,mode="wb") as gz, tarfile.open(fileobj=gz,mode="w|") as out:
        for key,blob in sorted(payload.items()):
            e=tarfile.TarInfo(key);e.size=len(blob);e.mode=0o755 if key.startswith("bin/") else 0o644
            out.addfile(e,io.BytesIO(blob))
    p=frozen["protocol"]
    count = len(p["inputs"])*len(p["factors"])*len(p["solvers"])*p["grid_repeats"]+len(p["target_ms"])*p["target_repeats"]
    (HERE/"plan.json").write_bytes(payload["plan.json"])
    (HERE/"registration.json").write_bytes(encode(dict(archive_sha256=sha(dest.read_bytes()),expected_rows={".":count},
        base_files=parent["base_files"],base_archive_sha256=parent["base_archive_sha256"],payload={k:sha(v) for k,v in payload.items()})))


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source",type=Path);cli.add_argument("dest",type=Path)
    args=cli.parse_args();build(args.source,args.dest)
