"""Build a deterministic guest overlay from the registered width study and public calibration."""
import argparse
import gzip
import io
import json
from fractions import Fraction
from pathlib import Path
import runpy
from statistics import median
import subprocess
import tarfile
import tempfile

from panel import sha

HERE = Path(__file__).resolve().parent
OLD = HERE.parent / "gce-v13-edit-memory"
tools = runpy.run_path(str(HERE.parent / "gce-v13-edit-distance/prepare.py"))
scripts = HERE.parents[2] / "scripts"
import sys
sys.path.insert(0, str(scripts))
from verify_durante_native_boundaries import model_binding, POLICY_FIELDS

WIDTH = "bc18f036054bad5aa47774234f7732ee5ac896b40e92add7e52830859c004361"


def calibrated():
    archive = OLD / "evidence/primary.tar.gz"
    host = json.loads((OLD / "evidence/infrastructure.json").read_bytes())["primary"]
    if sha(archive.read_bytes()) != host["raw_sha256"]:
        raise ValueError("historical calibration archive changed")
    original = json.loads((OLD / "plan.json").read_bytes())
    prices, baseline = [], []
    with tarfile.open(archive) as tar:
        for line in tar.extractfile("output/trials.jsonl"):
            row = json.loads(line)
            stage, _, _, size, solver, factor = row["cell"]
            if stage == "after" or factor != "ample":
                continue
            rec = row["receipt"]
            shadow = rec["work_measurement_shadow"]["response"]
            report, execution = shadow["work_measurement"], shadow["work_measurement_execution"]
            if rec["status"] != "Accepted" or not report["complete"] or not execution["output_matches"]:
                raise ValueError("invalid historical completion")
            prices.append(Fraction(rec["cpu_time_ns"], report["instructions"] + report["rep_bytes"]))
            if stage == "before" and solver == "two-row":
                a, b = original["inputs"]["edit-memory"][str(size)]["stdin"].splitlines()
                baseline.append(Fraction(rec["cpu_time_ns"], len(a) * len(b)))
            estimate = execution["time_estimate"]
    if len(prices) != 34 or len(baseline) != 10:
        raise ValueError("historical calibration population changed")
    low = min(prices)
    policy = {k: estimate[k] for k in POLICY_FIELDS if k in estimate}
    if model_binding(policy, estimate["runtime_options_id"]) != original["runtime"]["binding"]:
        raise ValueError("historical time policy differs")
    policy.update(model_id="edit-live-lower", reference_id="edit-memory-ample-primary",
                  instruction_ns_numerator=low.numerator, rep_byte_ns_numerator=low.numerator,
                  ns_denominator=low.denominator)
    return dict(lower=str(low), upper=str(max(prices)), baseline_per_cell=str(median(baseline)), policy=policy,
                binding=model_binding(policy, estimate["runtime_options_id"]), historical_sha256=host["raw_sha256"])


def build(width, destination, compiler):
    if sha(width.read_bytes()) != WIDTH:
        raise ValueError("unexpected controlled ELF archive")
    protocol = json.loads((HERE / "protocol.json").read_bytes())
    plan = dict(protocol=protocol, **calibrated())
    old = json.loads((OLD / "plan.json").read_bytes())
    plan.update(runtime=old["runtime"], controller=old["controller"], width_archive=WIDTH, inputs={},
                compiler=subprocess.check_output([compiler, "-dumpfullversion"], text=True).strip(), flags=tools["FLAGS"])
    for n, m, seed1, seed2, alphabet in protocol["new_inputs"]:
        a, b = tools["text"](n, seed1, alphabet), tools["text"](m, seed2, alphabet)
        def limit(f):
            ns = n * m * Fraction(plan["baseline_per_cell"]) * Fraction(f) / 1_000_000
            return -(-ns.numerator // ns.denominator)
        plan["inputs"][str(n)] = dict(stdin=f"{a}\n{b}\n", expected_stdout=f"{tools['bit_distance'](a, b)}\n",
                                      limits_ms=[limit(f) for f in protocol["factors"]])
    payload = {}
    with tarfile.open(width) as tar:
        for name in protocol["solvers"]:
            if name != "bit-vector":
                payload["bin/"+name] = tar.extractfile("bin/small-"+name).read()
    with tempfile.TemporaryDirectory() as temp:
        exe = Path(temp)/"bit-vector"
        subprocess.run([compiler, *tools["FLAGS"], HERE/"bit-vector.cpp", "-o", exe], check=True)
        for i in [*plan["inputs"].values(), dict(stdin="kitten\nsitting\n", expected_stdout="3\n"),
                  dict(stdin="\nabc\n", expected_stdout="3\n")]:
            if subprocess.check_output([exe], input=i["stdin"].encode()) != i["expected_stdout"].encode():
                raise ValueError("bit-vector output")
        payload["bin/bit-vector"] = exe.read_bytes()
    plan["binaries"] = {k.removeprefix("bin/"):sha(v) for k,v in payload.items()}
    if len(set(plan["binaries"].values())) != len(plan["binaries"]):
        raise ValueError("duplicate solver ELF")
    plan["bit_vector_source_sha256"] = sha((HERE/"bit-vector.cpp").read_bytes())
    payload.update({k:(HERE/k).read_bytes() for k in ("guest.py", "panel.py")})
    payload["plan.json"] = tools["encoded"](plan)
    base = json.loads((OLD/"registration.json").read_bytes())
    with destination.open("xb") as raw, gzip.GzipFile(fileobj=raw, filename="", mtime=0, mode="wb") as gz, tarfile.open(fileobj=gz,mode="w|") as tar:
        for name, data in sorted(payload.items()):
            entry = tarfile.TarInfo(name)
            entry.size, entry.mode = len(data), (0o755 if name.startswith("bin/") else 0o644)
            tar.addfile(entry, io.BytesIO(data))
    count = len(protocol["new_inputs"])*len(protocol["solvers"])*len(protocol["factors"])*protocol["repetitions"]
    reg = dict(archive_sha256=sha(destination.read_bytes()), payload={k:sha(v) for k,v in payload.items()},
               base_archive_sha256=base["base_archive_sha256"], base_files=base["base_files"], expected_rows={".": count})
    (HERE/"plan.json").write_bytes(payload["plan.json"])
    (HERE/"registration.json").write_bytes(tools["encoded"](reg))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("width", type=Path)
    ap.add_argument("destination", type=Path)
    ap.add_argument("--compiler", default="g++")
    args = ap.parse_args()
    build(args.width, args.destination, args.compiler)
