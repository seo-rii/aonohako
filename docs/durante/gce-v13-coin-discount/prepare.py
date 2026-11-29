"""Bind the two live clocks and reconstruct the registered four-solver guest overlay."""
import argparse
from collections import defaultdict
from fractions import Fraction
import gzip
import hashlib
import io
import json
from pathlib import Path
import sys
import tarfile

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / "gce-v13-coin-live"
PAIRED = HERE.parent / "gce-v13-edit-cutoff-cost"
sys.path.append(str(HERE.parents[2] / "scripts"))
from verify_durante_native_boundaries import model_binding

PARENT = "796a4b2e0b035829db291ae0c156e54cdfd3dd05e1a361a2ce8d586009c04f94"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def encode(value):
    return (json.dumps(value,indent=2)+"\n").encode()


def discounted(previous_min, groups):
    if not groups or any(len(values) != 6 or min(values) <= 0 for values in groups.values()):
        raise ValueError("expected six complete positive prices in every calibration group")
    minimum = min(previous_min, *(min(v) for v in groups.values()))
    factor = min(min(v) / max(v) for v in groups.values())
    quantized = Fraction(minimum * factor * 1_000_000 // 1, 1_000_000)
    if not 0 < quantized <= minimum * factor:
        raise ValueError("invalid lower price")
    return minimum, factor, quantized


def plan():
    source = read(SOURCE/"plan.json")
    reg = read(SOURCE/"registration.json")
    if sha((SOURCE/"registration.json").read_bytes()) != PARENT or sha((SOURCE/"plan.json").read_bytes()) != reg["payload"]["plan.json"]:
        raise ValueError("source registration changed")
    hosts = read(SOURCE/"evidence/infrastructure.json")
    proto = read(HERE/"protocol.json")
    if any(proto[k] != source["protocol"][k] for k in ("solvers","problem_id","nominal_wall_ms","nominal_memory_mb","output_bytes","raw_limits")):
        raise ValueError("different public contract")
    groups = defaultdict(list)
    options_ids = set()
    for phase in ("primary", "repeat"):
        path = SOURCE/"evidence"/(phase+".tar.gz")
        if sha(path.read_bytes()) != hosts[phase]["raw_sha256"]:
            raise ValueError("source HTTP archive changed")
        seen = set()
        with tarfile.open(path) as f:
            for row in map(json.loads,f.extractfile("output/trials.jsonl")):
                rep,size,solver,limit = row["cell"]
                if limit != 3000:
                    continue
                key = (rep,size,solver)
                if key in seen or rep not in range(3):
                    raise ValueError("duplicate ample request")
                seen.add(key)
                n = row["requests"]["native"]; c = row["requests"]["clock"]
                meter = c["receipt"]["work_measurement"]
                exe = c["receipt"]["work_measurement_execution"]
                if (n["receipt"]["status"] != "Accepted" or n["receipt"]["verdict_source"] != "stdout" or
                    n["receipt"].get("cpu_time_normalization") is not None or n["receipt"].get("cpu_time_sampling") is not None or
                    c["receipt"]["status"] != "Accepted" or exe["state"] != "complete" or not exe["output_matches"] or
                    not meter["complete"] or meter["quality"] != "uninterrupted" or n["stdout"] != c["stdout"] or
                    c["stdout"] != source["inputs"][size]["expected_stdout"] or exe["clock"]["model_binding"] != source["binding"]):
                    raise ValueError("ineligible ample calibration pair")
                work = meter["instructions"] + meter["rep_bytes"]
                groups[size,solver].append(Fraction(n["receipt"]["cpu_time_ns"],work))
                options_ids.add(exe["time_estimate"]["runtime_options_id"])
        if len(seen) != 24:
            raise ValueError("incomplete source boot")
    if set(groups) != {(s,k) for s in source["inputs"] for k in proto["solvers"]} or len(options_ids) != 1:
        raise ValueError("different factored measurement groups")
    opts, = options_ids
    previous = Fraction(source["lower"])
    minimum, factor, lo = discounted(previous, groups)
    policy = dict(source["policy"], model_id="coin-variation-lower", reference_id="coin-ample-variation",
                  instruction_ns_numerator=lo.numerator, rep_byte_ns_numerator=lo.numerator, ns_denominator=lo.denominator)
    records = {}
    for size, entry in source["inputs"].items():
        grid = [ms for ms in entry["limits_ms"] if ms != 3000]
        extra = proto["target_ms"] if proto["target"] == size else []
        records[size] = dict(entry,grid_ms=grid,limits_ms=sorted(set(grid + extra)))
    return dict(protocol=proto,inputs=records,runtime=source["runtime"],controller=source["controller"],binaries=source["binaries"],
                minimum=str(minimum),variation_factor=str(factor),calibration_archives={k:v["raw_sha256"] for k,v in hosts.items()},
                upper=source["upper"],historical_lower=source["lower"],lower=str(lo),policy=policy,binding=model_binding(policy,opts),
                upper_policy=source["policy"],upper_binding=source["binding"],runtime_options_id=opts)


def build(path, dest):
    source = read(SOURCE/"registration.json")
    if sha(path.read_bytes()) != source["archive_sha256"]:
        raise ValueError("different original guest overlay")
    frozen = plan()
    files = {"plan.json":encode(frozen),"cutoff.py":(HERE/"cutoff.py").read_bytes()}
    original = (PAIRED/"guest.py").read_bytes()
    if original.count(b"from panel import environment, request, sha") != 1:
        raise ValueError("unexpected paired guest import")
    files["guest.py"] = original.replace(b"from panel import environment, request, sha", b"from coin_panel import environment, request, sha")
    with tarfile.open(path) as f:
        for name in ["coin_panel.py","panel.py",*("bin/"+s for s in frozen["binaries"])]:
            files[name] = f.extractfile(name).read()
            if sha(files[name]) != source["payload"][name]:
                raise ValueError("original guest member changed")
    with dest.open("xb") as raw, gzip.GzipFile(filename="",mode="wb",fileobj=raw,mtime=0) as gz, tarfile.open(fileobj=gz,mode="w|") as f:
        for name,data in sorted(files.items()):
            info=tarfile.TarInfo(name); info.size=len(data); info.mode=0o755 if name.startswith("bin/") else 0o644
            f.addfile(info,io.BytesIO(data))
    reg=dict(archive_sha256=sha(dest.read_bytes()),payload={k:sha(v) for k,v in files.items()},
             base_archive_sha256=source["base_archive_sha256"],base_files=source["base_files"],expected_rows={".":117})
    (HERE/"plan.json").write_bytes(encode(frozen))
    (HERE/"registration.json").write_bytes(encode(reg))


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("parent_overlay",type=Path)
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    build(args.parent_overlay,args.output)
