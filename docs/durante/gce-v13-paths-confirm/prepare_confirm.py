"""Freeze the ordinary-HTTP controller, both upper clock bindings and selected graph bytes."""
import argparse
from fractions import Fraction
import gzip
import io
import json
from pathlib import Path
import sys
import tarfile

HERE = Path(__file__).resolve().parent
LIVE = HERE.parent/"gce-v13-paths-live"
MARGIN = HERE.parent/"gce-v13-paths-margin"
sys.path.append(str(HERE.parent/"gce-v13-edit-live"))
sys.path.append(str(HERE.parents[2]/"scripts"))
from panel import sha
from verify_durante_native_boundaries import model_binding


def read(path):
    return json.loads(path.read_bytes())


def encoded(obj):
    return (json.dumps(obj,indent=2)+"\n").encode()


def derive():
    proto = read(HERE/"protocol.json")
    if sha((MARGIN/"registration.json").read_bytes()) != proto["margin_registration_sha256"]:
        raise ValueError("different margin registration")
    margin, live = read(MARGIN/"plan.json"), read(LIVE/"plan.json")
    reg = read(MARGIN/"registration.json")
    if sha((MARGIN/"plan.json").read_bytes()) != reg["payload"]["plan.json"]:
        raise ValueError("different margin plan")
    if sha((LIVE/"plan.json").read_bytes()) != read(LIVE/"registration.json")["payload"]["plan.json"]:
        raise ValueError("different previous upper price source")
    options = read(HERE.parent/"gce-v13-judge-transfer/evidence/primary/v13/counter-probe.json")["rows"][0][
        "receipt"]["work_measurement_execution"]["time_estimate"]["runtime_options_id"]
    models = {}
    for name,src in (("old",live),("corrected",margin)):
        price = Fraction(src["upper"])
        if model_binding(src["policy"], options) != src["binding"]:
            raise ValueError("historical model binding")
        policy = dict(src["policy"],model_id="paths-confirm-"+name+"-upper",
                      instruction_ns_numerator=price.numerator,rep_byte_ns_numerator=price.numerator,ns_denominator=price.denominator)
        models[name] = dict(policy=policy,binding=model_binding(policy,options),price=str(price))
    inputs,binaries = {},{}
    for size,solver,ms in proto["cells"]:
        source = margin["inputs"][size]
        if ms not in source["limits_ms"]:
            raise ValueError("unregistered source deadline")
        if size not in inputs:
            inputs[size] = dict(stdin=source["stdin"],expected_stdout=source["expected_stdout"],limits_ms=[])
        inputs[size]["limits_ms"].append(ms)
        binaries[solver]=margin["binaries"][solver]
    return dict(protocol=proto,runtime=margin["runtime"],runtime_options_id=options,binaries=binaries,
                models=models,inputs=inputs),reg


def build(margin_overlay, controller, destination):
    plan,parent = derive()
    if sha(margin_overlay.read_bytes()) != parent["archive_sha256"] or sha(controller.read_bytes()) != plan["protocol"]["controller_sha256"]:
        raise ValueError("different controller build or registered graph payload")
    with tarfile.open(margin_overlay) as src:
        payload = {k:src.extractfile(k).read() for k in ["panel.py","coin_panel.py",*["bin/"+s for s in plan["binaries"]]]}
    if any(sha(v) != parent["payload"][k] for k,v in payload.items()):
        raise ValueError("different contestant or wire client")
    payload.update({k:(HERE/k).read_bytes() for k in ("guest.py","confirm_panel.py")})
    payload.update({"controller":controller.read_bytes(),"plan.json":encoded(plan)})
    with destination.open("xb") as raw, gzip.GzipFile(fileobj=raw,mode="wb",filename="",mtime=0) as gz, tarfile.open(fileobj=gz,mode="w|") as out:
        for name,blob in sorted(payload.items()):
            info = tarfile.TarInfo(name)
            info.size,info.mode = len(blob),(0o755 if name.startswith("bin/") or name=="controller" else 0o644)
            out.addfile(info,io.BytesIO(blob))
    proto=plan["protocol"]
    count=len(proto["cells"])*len(proto["arms"])*proto["repetitions"]
    reg=dict(archive_sha256=sha(destination.read_bytes()),payload={k:sha(v) for k,v in payload.items()},
             base_archive_sha256=parent["base_archive_sha256"],base_files=parent["base_files"],expected_rows={".":count})
    (HERE/"plan.json").write_bytes(payload["plan.json"])
    (HERE/"registration.json").write_bytes(encoded(reg))


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for key in ("margin_overlay","controller","destination"):
        p.add_argument(key,type=Path)
    args=p.parse_args()
    build(args.margin_overlay,args.controller,args.destination)
