"""Reprice the five existing cases and preserve the baseline configurations and request bytes."""
import argparse
from collections import Counter
from fractions import Fraction
import json
from pathlib import Path
import sys
import tarfile

HERE = Path(__file__).resolve().parent
SHARED = HERE.parent / "gce-v13-shared-graph-edit"
sys.path.insert(0, str(SHARED))
sys.path.append(str(HERE.parents[2] / "scripts"))
from prepare_shared import REGISTRY, load, sha
from prepare_pilot import read_archive, write_guest
from shared_panel import ordinary
from verify_durante_native_boundaries import model_binding

MODELS = "AONOHAKO_DURANTE_TIME_MODELS"


def historical_retention(model, parent, study):
    prediction = {}
    price = Fraction(model["price"])
    for phase, digest in study["previous_journals"].items():
        archive = SHARED / "evidence" / (phase + ".tar.gz")
        if sha(archive.read_bytes()) != digest:
            raise ValueError("different earlier shared-clock receipts")
        baseline, retained, lost = Counter(), Counter(), Counter()
        with tarfile.open(archive) as source:
            for row in map(json.loads, source.extractfile("output/trials.jsonl")):
                result = row["result"]
                if row["arm"] != "candidate" or result.get("work_measurement_judgment") is None:
                    continue
                size, solver, ms, mode = row["cell"]
                report = result["work_measurement"]
                if not report["complete"] or report["quality"] != "uninterrupted" or result["status"] not in ("Accepted", "Wrong Answer"):
                    raise ValueError("incomplete earlier direct result")
                family = parent["problem_ids"][size]
                baseline[family] += 1
                if price * (report["instructions"] + report["rep_bytes"]) <= ms * 1_000_000:
                    retained[family] += 1
                else:
                    lost[size, solver, ms, mode] += 1
        prediction[phase] = dict(baseline=dict(baseline), retained=dict(retained),
                                 lost=[dict(cell=list(cell), trials=count) for cell, count in sorted(lost.items())])
    return prediction


def derive():
    study = load(HERE / "protocol.json")
    parent_bytes = (SHARED / "registration.json").read_bytes()
    if sha(parent_bytes) != study["parent_registration_sha256"]:
        raise ValueError("different shared-clock registration")
    reg = json.loads(parent_bytes)
    parent_bytes = (SHARED / "plan.json").read_bytes()
    if sha(parent_bytes) != reg["payload"]["plan.json"]:
        raise ValueError("different shared-clock plan")
    previous = json.loads(parent_bytes)
    baseline = previous["models"]["candidate"]
    price = Fraction(baseline["price"]) * Fraction(study["price_multiplier"])
    policy = dict(baseline["policy"], model_id="shared-four-thirds-upper", instruction_ns_numerator=price.numerator,
                  rep_byte_ns_numerator=price.numerator, ns_denominator=price.denominator)
    candidate = dict(price=str(price), policy=policy, binding=model_binding(policy, previous["runtime_options_id"]))
    plan = dict(previous, models=dict(baseline=baseline, candidate=candidate),
                protocol=dict(previous["protocol"], arms=["native", "baseline", "candidate"], thresholds=study["thresholds"]),
                comparison_sha256=sha((HERE / "protocol.json").read_bytes()),
                historical_retention=historical_retention(candidate, previous, study))
    return plan, reg, previous


def repriced_environment(raw, plan):
    env = json.loads(raw)
    models = json.loads(env[MODELS])
    model, = models["models"]
    profile, = models["profiles"]
    candidate = plan["models"]["candidate"]
    baseline = plan["models"]["baseline"]
    if model["model_id"] != profile["model_id"] or model["model_id"] != baseline["policy"]["model_id"]:
        raise ValueError("unexpected original model identity")
    model["model_id"] = profile["model_id"] = candidate["policy"]["model_id"]
    for field in ("instruction_ns_numerator", "rep_byte_ns_numerator", "ns_denominator"):
        if model["coefficients"][field] != baseline["policy"][field]:
            raise ValueError("unexpected original work price")
        model["coefficients"][field] = candidate["policy"][field]
    env[MODELS] = json.dumps(models)
    registry = json.loads(env[REGISTRY])
    for case in registry["cases"]:
        if case["model_binding"] != baseline["binding"]:
            raise ValueError("unexpected baseline registry binding")
        case["model_binding"] = candidate["binding"]
    env[REGISTRY] = json.dumps(registry)
    return (json.dumps(env, indent=2, sort_keys=True) + "\n").encode()


def build(shared_overlay, destination):
    plan, parent, _ = derive()
    files = read_archive(shared_overlay, parent)
    for role in ("controller", "worker"):
        key = role + "-env.json"
        files["candidate-" + key] = repriced_environment(files[key], plan)
    before = b"from shared_panel import environment_for, ordinary, schedule"
    if files["guest.py"].count(before) != 1:
        raise ValueError("different shared guest entry")
    files["guest.py"] = files["guest.py"].replace(before, before.replace(b"shared_panel", b"cost_panel"))
    files["cost_panel.py"] = (HERE / "cost_panel.py").read_bytes()
    write_guest(HERE, destination, plan, files, parent, request_builder=ordinary)
    if load(HERE / "registration.json")["request_sha256"] != parent["request_sha256"]:
        raise ValueError("ordinary request bytes changed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("shared_overlay", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    build(args.shared_overlay, args.destination)
