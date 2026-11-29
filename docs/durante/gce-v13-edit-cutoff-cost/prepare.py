"""Rebuild the crossover experiment from the two registered binary packages."""
import argparse
import gzip
import io
from math import ceil
import json
from collections import Counter
from fractions import Fraction
from pathlib import Path
import runpy
import sys
import tarfile

HERE = Path(__file__).resolve().parent
LIVE = HERE.parent / "gce-v13-edit-live"
WRONG = HERE.parent / "gce-v13-edit-live-verdicts"
sys.path.insert(0, str(LIVE))
from panel import sha

parent = runpy.run_path(str(LIVE / "prepare.py"))
tools = parent["tools"]


def read(path):
    return json.loads(path.read_bytes())


def calibration_factors(old):
    path = LIVE / "evidence/primary.tar.gz"
    if sha(path.read_bytes()) != read(LIVE / "evidence/infrastructure.json")["primary"]["raw_sha256"]:
        raise ValueError("changed training observations")
    counts = {factor: Counter() for factor in old["protocol"]["factors"]}
    with tarfile.open(path) as archive:
        for row in map(json.loads, archive.extractfile("output/trials.jsonl")):
            _, size, _, limit = row["cell"]
            index = old["inputs"][size]["limits_ms"].index(limit)
            counts[old["protocol"]["factors"][index]][row["route"]] += 1
    if any(sum(group.values()) != 42 for group in counts.values()):
        raise ValueError("incomplete training population")
    return [f for f, c in counts.items() if c["fallback"] and not c["timed_out"]]


def plan():
    old = read(LIVE / "plan.json")
    oldreg = read(LIVE / "registration.json")
    if sha((LIVE / "plan.json").read_bytes()) != oldreg["payload"]["plan.json"]:
        raise ValueError("changed parent plan")
    proto = read(HERE / "protocol.json")
    for key in ("repetitions", "factors"):
        if proto[key] != old["protocol"][key]:
            raise ValueError("factor or repetition mismatch")
    result = {k:old[k] for k in ("runtime", "controller", "lower", "upper", "policy", "binding", "baseline_per_cell")}
    settings = {k:old["protocol"][k] for k in ("nominal_wall_ms", "nominal_memory_mb", "output_bytes", "raw_limits")}
    result.update(protocol={**proto, **settings}, inputs={}, early_factors=calibration_factors(old))
    upper = Fraction(old["upper"])
    policy = dict(old["policy"], model_id="edit-early-fallback-upper",
                  instruction_ns_numerator=upper.numerator, rep_byte_ns_numerator=upper.numerator,
                  ns_denominator=upper.denominator)
    runtime = read(HERE.parent / "gce-v13-judge-transfer/evidence/primary/v13/counter-probe.json")
    options = runtime["rows"][0]["receipt"]["work_measurement_execution"]["time_estimate"]["runtime_options_id"]
    result.update(upper_policy=policy, upper_binding=parent["model_binding"](policy, options), runtime_options_id=options)
    ns = Fraction(old["baseline_per_cell"])
    for n, m, seed_a, seed_b, alphabet in proto["inputs"]:
        a = tools["text"](n, seed_a, alphabet)
        b = tools["text"](m, seed_b, alphabet)
        limits = [ceil(n * m * ns * Fraction(f) / 1_000_000) for f in proto["factors"]]
        result["inputs"][str(n)] = dict(stdin=f"{a}\n{b}\n", expected_stdout=f"{tools['bit_distance'](a,b)}\n", limits_ms=limits)
    binaries = old["binaries"] | read(WRONG / "plan.json")["binaries"]
    result["binaries"] = {k:binaries[k] for k in proto["solvers"]}
    return result


def build(original, wrong, destination):
    config = plan()
    payload = {k:(HERE/k).read_bytes() for k in ("guest.py", "cutoff.py")}
    payload.update({"panel.py":(LIVE/"panel.py").read_bytes(), "verdict.py":(WRONG/"verdict.py").read_bytes(),
                    "plan.json":tools["encoded"](config)})
    for previous, source in ((LIVE, original), (WRONG, wrong)):
        registration = read(previous / "registration.json")
        if sha(source.read_bytes()) != registration["archive_sha256"]:
            raise ValueError("unexpected source package")
        with tarfile.open(source) as arc:
            for solver, digest in config["binaries"].items():
                key = "bin/" + solver
                if registration["payload"].get(key) == digest:
                    blob = arc.extractfile(key).read()
                    if sha(blob) != digest:
                        raise ValueError("changed solver")
                    payload[key] = blob
    if sum(k.startswith("bin/") for k in payload) != len(config["binaries"]):
        raise ValueError("missing solver")
    with destination.open("xb") as raw, gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as gz, tarfile.open(fileobj=gz, mode="w|") as tar:
        for name, blob in sorted(payload.items()):
            item = tarfile.TarInfo(name)
            item.size, item.mode = len(blob), (0o755 if name.startswith("bin/") else 0o644)
            tar.addfile(item, io.BytesIO(blob))
    base = read(LIVE / "registration.json")
    count = len(config["inputs"])*len(config["binaries"])*len(config["protocol"]["factors"])*config["protocol"]["repetitions"]
    output = dict(archive_sha256=sha(destination.read_bytes()), payload={k:sha(v) for k,v in payload.items()},
                  base_files=base["base_files"], base_archive_sha256=base["base_archive_sha256"], expected_rows={".":count})
    (HERE / "plan.json").write_bytes(payload["plan.json"])
    (HERE / "registration.json").write_bytes(tools["encoded"](output))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("original", "wrong", "destination"):
        parser.add_argument(key, type=Path)
    build(**vars(parser.parse_args()))
