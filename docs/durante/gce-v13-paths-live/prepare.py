"""Register held-out shortest-paths cutoffs and build the public guest overlay."""
import argparse
from collections import defaultdict
from fractions import Fraction
import gzip
import io
import json
from pathlib import Path
import runpy
from statistics import median
import subprocess
import sys
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
TRAIN = HERE.parent / "gce-shortest-paths-boundary"
COIN = HERE.parent / "gce-v13-coin-live"
PILOT = HERE.parent / "gce-qualified-judge"
common = runpy.run_path(str(COIN / "prepare.py"))
corpus = runpy.run_path(str(PILOT / "corpus.py"))
read, encoded, sha = (common[name] for name in ("read", "encoded", "sha"))
guest_files = common["guest_files"]
from verify_durante_native_boundaries import POLICY_FIELDS, model_binding


def calibration():
    source = TRAIN / "evidence/v13/primary/trials.jsonl.gz"
    historical = read(TRAIN / "registration.json")["plans"]["v13"]
    cases = {k:v for k,v in historical["cases"].items() if "ample" in v["limits"]}
    native, counts = defaultdict(list), defaultdict(list)
    with gzip.open(source) as trace:
        for row in map(json.loads, trace):
            if row["boundary"] != "ample":
                continue
            name = row["case_id"]
            case, receipt = cases[name], row["receipt"]
            if (row["time_ms"] != case["limits"]["ample"] or row["stdin_sha256"] != sha(case["stdin"].encode())
                    or row["binary_sha256"] != case["binary_sha256"] or row["stdout"] != case["expected_stdout"]
                    or receipt["status"] != "Accepted" or receipt.get("cpu_time_sampling")):
                raise ValueError("different or ineligible ample trial")
            if row["kind"] == "native":
                if receipt["verdict_source"] != "stdout" or receipt["cpu_time_ns"] <= 0:
                    raise ValueError("ineligible historical CPU")
                native[name].append(receipt["cpu_time_ns"])
            elif row["kind"] == "shared":
                work, execution = receipt["work_measurement"], receipt["work_measurement_execution"]
                if not (work["complete"] and work["quality"] == "uninterrupted" and execution["output_matches"]
                        and execution["termination_source"] == "stdout"):
                    raise ValueError("ineligible historical work")
                estimate = execution["time_estimate"]
                policy = {k: estimate[k] for k in POLICY_FIELDS if k in estimate}
                options = estimate["runtime_options_id"]
                if model_binding(policy,options) != historical["baseline_binding"]:
                    raise ValueError("wrong historical binding")
                counts[name].append(work["instructions"] + work["rep_bytes"])
            else:
                raise ValueError("unknown historical arm")
    if len(cases) != 12 or any((len(native[k]),len(counts[k])) != (3,2) for k in cases):
        raise ValueError("incomplete calibration population")
    prices = [Fraction(t,w) for name in cases for t in native[name] for w in counts[name]]
    low, high = min(prices), max(prices)
    policy.update(model_id="paths-live-lower", reference_id="paths-boundary-v13-ample-primary",
                  instruction_ns_numerator=low.numerator, rep_byte_ns_numerator=low.numerator, ns_denominator=low.denominator)
    vertices = int(cases["block8"]["stdin"].split()[0])
    return dict(lower=str(low), upper=str(high), reference_ns_per_vertex=str(Fraction(median(native["block8"]),vertices)),
                calibration_sha256=sha(source.read_bytes()), policy=policy, binding=model_binding(policy,options))


def inputs(proto, reference):
    result = {}
    for args in proto["inputs"]:
        n = args[0]
        limits = [-(-Fraction(factor)*reference*n // 1_000_000) for factor in proto["factors"]]
        if str(n) in result or len(set(limits)) != len(limits) or max(limits) >= proto["ample_ms"]:
            raise ValueError("colliding cutoffs")
        result[str(n)] = dict(stdin=" ".join(map(str,args))+"\n", expected_stdout=str(corpus["shortest_paths"](*args))+"\n",
                              limits_ms=limits+[proto["ample_ms"]])
    return result


def build(destination, compiler):
    proto = read(HERE/"protocol.json")
    shared_reg, shared_plan = read(COIN/"registration.json"), read(COIN/"plan.json")
    plan = dict(protocol=proto, **calibration(), runtime=shared_plan["runtime"], controller=shared_plan["controller"],
                flags=list(corpus["FLAGS"]), compiler=subprocess.check_output([compiler,"-dumpfullversion"],text=True).strip(),
                radix_source_sha256=sha((HERE/"radix.cpp").read_bytes()))
    plan["inputs"] = inputs(proto, Fraction(plan["reference_ns_per_vertex"]))
    manifest = read(TRAIN/"registration.json")["plans"]["v13"]["cases"]
    payload = guest_files()
    flags = {"block8":"-DBLOCK_SIZE=8", "block2048":"-DBLOCK_SIZE=2048", "ordered_set":"-DORDERED_SET"}
    with tempfile.TemporaryDirectory() as tmp:
        exe = Path(tmp)/"Main"
        for solver in proto["solvers"]:
            args = [flags[solver], TRAIN/"variants.cpp"] if solver in flags else [HERE/"radix.cpp"]
            subprocess.run([compiler,*plan["flags"],*args,"-o",exe], check=True)
            payload["bin/"+solver] = exe.read_bytes()
            if solver in flags and sha(payload["bin/"+solver]) != manifest[solver]["binary_sha256"]:
                raise ValueError("historical ELF differs: " + solver)
            for data in plan["inputs"].values():
                if subprocess.check_output([exe],input=data["stdin"].encode()).decode() != data["expected_stdout"]:
                    raise ValueError("shortest-paths oracle disagrees: " + solver)
    plan["binaries"] = {s:sha(payload["bin/"+s]) for s in proto["solvers"]}
    payload["plan.json"] = encoded(plan)
    with destination.open("xb") as raw, gzip.GzipFile(fileobj=raw,mode="wb",filename="",mtime=0) as gz, tarfile.open(fileobj=gz,mode="w|") as out:
        for name,data in sorted(payload.items()):
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(data), (0o755 if name.startswith("bin/") else 0o644)
            out.addfile(info,io.BytesIO(data))
    count = sum(len(d["limits_ms"]) for d in plan["inputs"].values()) * len(proto["solvers"]) * proto["repetitions"]
    reg = dict(archive_sha256=sha(destination.read_bytes()),payload={k:sha(v) for k,v in payload.items()},
               base_archive_sha256=shared_reg["base_archive_sha256"],base_files=shared_reg["base_files"],expected_rows={".":count})
    (HERE/"plan.json").write_bytes(payload["plan.json"])
    (HERE/"registration.json").write_bytes(encoded(reg))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination",type=Path)
    parser.add_argument("--compiler",default="g++")
    args = parser.parse_args()
    build(args.destination,args.compiler)
