"""Freeze a minimum-coins live judging panel and reconstruct its exact guest payload."""
import argparse
from fractions import Fraction
import gzip
import io
import json
from pathlib import Path
from statistics import median
import subprocess
import sys
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
LIVE = HERE.parent / "gce-v13-edit-live"
TRAIN = HERE.parent / "gce-v13-coin-reuse"
sys.path.insert(0, str(LIVE))
sys.path.insert(0, str(HERE.parents[2] / "scripts"))
from panel import sha
from verify_durante_native_boundaries import model_binding, POLICY_FIELDS

FLAGS = ["-std=c++20", "-O2", "-static", "-s", "-Wl,--build-id=none"]


def read(path):
    return json.loads(path.read_bytes())


def encoded(data):
    return (json.dumps(data, indent=2) + "\n").encode()


def minimum_coins(target, coins):
    """Represent a target by replacing largest coins in a candidate optimal solution."""
    if target < 0 or 1 not in coins or min(coins) < 1:
        raise ValueError("the registered oracle expects a nonnegative target and a unit coin")
    largest = max(coins)
    reductions = sorted({largest - c for c in coins if c < largest})
    replacements = [0]
    for count in range((target + largest - 1) // largest, target + 1):
        deficit = count * largest - target
        while len(replacements) <= deficit:
            d = len(replacements)
            replacements.append(1 + min((replacements[d-v] for v in reductions if v <= d), default=target+1))
        if replacements[deficit] <= count:
            return count
    raise AssertionError("unit coin guarantees a solution")


def calibration():
    archive = TRAIN / "evidence/primary.tar.gz"
    host = read(TRAIN / "evidence/infrastructure.json")["primary"]
    historical = read(TRAIN / "plan.json")
    if sha(archive.read_bytes()) != host["raw_sha256"]:
        raise ValueError("historical primary archive changed")
    prices, reference = [], []
    with tarfile.open(archive) as src:
        for row in map(json.loads, src.extractfile("output/trials.jsonl")):
            stage, _, _, size, solver, factor = row["cell"]
            if stage == "after" or factor != "ample":
                continue
            native = row["receipt"]
            shadow = native["work_measurement_shadow"]["response"]
            work, execution = shadow["work_measurement"], shadow["work_measurement_execution"]
            if (native["status"] != "Accepted" or native["verdict_source"] != "stdout" or native.get("cpu_time_sampling") or
                    not work["complete"] or work["quality"] != "uninterrupted" or not execution["output_matches"]):
                raise ValueError("ineligible historical pair")
            prices.append(Fraction(native["cpu_time_ns"], work["instructions"] + work["rep_bytes"]))
            if stage == "before" and solver == "coin-first":
                reference.append(Fraction(native["cpu_time_ns"], size))
            estimate = execution["time_estimate"]
    if (len(prices),len(reference)) != (33,15):
        raise ValueError("different historical price population")
    policy = {k:estimate[k] for k in POLICY_FIELDS if k in estimate}
    opts = estimate["runtime_options_id"]
    if model_binding(policy, opts) != historical["runtime"]["binding"]:
        raise ValueError("historical model mismatch")
    low = min(prices)
    policy.update(model_id="coin-live-lower", reference_id="coin-reuse-ample-primary",
                  instruction_ns_numerator=low.numerator, rep_byte_ns_numerator=low.numerator, ns_denominator=low.denominator)
    return dict(lower=str(low), upper=str(max(prices)), reference_ns_per_target=str(median(reference)),
                calibration_sha256=host["raw_sha256"], policy=policy, binding=model_binding(policy,opts))


def inputs(protocol, reference):
    result = {}
    for target, coins in protocol["inputs"]:
        limits = [-(-Fraction(factor) * reference * target // 1_000_000) for factor in protocol["factors"]]
        if len(set(limits)) != len(limits) or max(limits) >= protocol["ample_ms"]:
            raise ValueError("colliding nominal limits")
        result[str(target)] = dict(stdin=f"{target} {len(coins)}\n" + " ".join(map(str,coins)) + "\n",
                                   expected_stdout=f"{minimum_coins(target,coins)}\n", limits_ms=limits+[protocol["ample_ms"]])
    return result


def guest_files():
    guest = (LIVE / "guest.py").read_bytes()
    if guest.count(b"from panel import ") != 1:
        raise ValueError("unexpected public guest imports")
    return {"guest.py":guest.replace(b"from panel import ",b"from coin_panel import "),
            "panel.py":(LIVE/"panel.py").read_bytes(), "coin_panel.py":(HERE/"coin_panel.py").read_bytes()}


def build(original, destination, compiler):
    base = read(TRAIN/"registration.json")
    if sha(original.read_bytes()) != base["archive_sha256"]:
        raise ValueError("different original coin payload")
    proto, historical = read(HERE/"protocol.json"), read(TRAIN/"plan.json")
    plan = dict(protocol=proto, **calibration(), runtime=historical["runtime"], controller=historical["controller"],
                training_payload=base["archive_sha256"], flags=FLAGS, frontier_source_sha256=sha((HERE/"frontier.cpp").read_bytes()),
                compiler=subprocess.check_output([compiler,"-dumpfullversion"],text=True).strip())
    plan["inputs"] = inputs(proto, Fraction(plan["reference_ns_per_target"]))
    edit = read(LIVE/"plan.json")
    plan["edit_comparison"] = {k:edit[k] for k in ("lower","upper")}
    payload = guest_files()
    with tarfile.open(original) as src:
        for solver, digest in historical["binaries"].items():
            blob = src.extractfile("bin/"+solver).read()
            if sha(blob) != digest:
                raise ValueError("different historical solver")
            payload["bin/"+solver] = blob
    with tempfile.TemporaryDirectory() as tmp:
        exe = Path(tmp)/"frontier"
        subprocess.run([compiler,*FLAGS,HERE/"frontier.cpp","-o",exe],check=True)
        payload["bin/frontier"] = exe.read_bytes()
        for solver in proto["solvers"]:
            exe.write_bytes(payload["bin/"+solver])
            exe.chmod(0o700)
            for data in plan["inputs"].values():
                if subprocess.check_output([exe],input=data["stdin"].encode()) != data["expected_stdout"].encode():
                    raise ValueError("solver output differs from the exact coin oracle")
    plan["binaries"] = {s:sha(payload["bin/"+s]) for s in proto["solvers"]}
    payload["plan.json"] = encoded(plan)
    with destination.open("xb") as raw, gzip.GzipFile(fileobj=raw,mode="wb",filename="",mtime=0) as gz, tarfile.open(fileobj=gz,mode="w|") as out:
        for name, data in sorted(payload.items()):
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(data), (0o755 if name.startswith("bin/") else 0o644)
            out.addfile(info,io.BytesIO(data))
    count = sum(len(data["limits_ms"]) for data in plan["inputs"].values())*len(proto["solvers"])*proto["repetitions"]
    reg = dict(archive_sha256=sha(destination.read_bytes()),payload={k:sha(v) for k,v in payload.items()},
               base_archive_sha256=base["base_archive_sha256"],base_files=base["base_files"],expected_rows={".":count})
    (HERE/"plan.json").write_bytes(payload["plan.json"])
    (HERE/"registration.json").write_bytes(encoded(reg))


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("earlier_coin_overlay",type=Path)
    p.add_argument("destination",type=Path)
    p.add_argument("--compiler",default="g++")
    args=p.parse_args()
    build(args.earlier_coin_overlay,args.destination,args.compiler)
