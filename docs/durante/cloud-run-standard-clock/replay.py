"""Compare one execution environment against ordinary and standardized pinned GCE time."""
import argparse
from fractions import Fraction
import importlib.util
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("paired_pages", HERE.parent / "cloud-run-page-clock/replay.py")
paired = importlib.util.module_from_spec(spec)
spec.loader.exec_module(paired)
REG_SHA = "e46dc861e5acdb815acfba8a87696d2c5731ff12022730be7b2df5b89fe669de"
FREEZE = "f8569eb1d1ab8cc4d09d2263b60f03b1abe1faeb"


def validate_nursery(identity):
    sizes = identity["nursery_bytes"]
    paired.require(identity["inherited_nursery_env"] is None, "unexpected inherited nursery override")
    if identity["policy_supported"]:
        paired.require(set(sizes) == {"default", "off"} and all(type(v) is int and v > 0 for v in sizes.values())
                       and sizes["off"] == 4 * 1024 * 1024, "unverified standardized or ordinary nursery")
    return sizes


def coverage(rows, keys):
    if not keys:
        raise ValueError("empty target group")
    errors = {k: Fraction(*rows[k]["estimate_ns"]) / rows[k]["reference_ns"] - 1 for k in keys}
    worst = max(errors, key=lambda k: abs(errors[k]))
    return dict(cases=len(errors), within_30=sum(abs(e) <= Fraction(3, 10) for e in errors.values()),
                worst_case=worst, worst_error=float(errors[worst]))


def evaluate(evidence):
    reg_file = HERE / "registration.json"
    result = paired.evaluate(evidence, reg_file=reg_file, registration_sha=REG_SHA, freeze=FREEZE,
                             extra_identity=("page_guest_sha256", "dreaming_manifest_sha256"))
    reg = paired.read(reg_file)
    old, unseen = reg["previous_targets"], reg["unseen_targets"]
    keys = [r["case"] for r in reg["targets"]]
    paired.require(len(old) == len(unseen) == 8 and keys == old + unseen and len(set(keys)) == 16,
                   "changed holdout partition")
    for phase, host in result["hosts"].items():
        host["nursery_bytes"] = validate_nursery(paired.read(evidence / phase / "identity.json"))
    ref = evidence / "gce"
    boot, platform, identity = (paired.read(ref / name) for name in ("boot-key.json", "platform.json", "identity.json"))
    paired.require(boot == dict(name=platform["name"], instance_id=platform["instance_id"], boot_id=identity["revision"],
                                cpu1_thread_siblings="1"), "GCE boot key does not match the measured worker")
    audit = paired.read(ref / "audit.json")
    paired.require(audit["inherited_nursery_env"] == identity["inherited_nursery_env"]
                   and audit["nursery_bytes"] == identity["nursery_bytes"], "GCE nursery audit differs")
    if result["complete"]:
        for method in result["methods"].values():
            method["coverage"] = {name: coverage(method["rows"], group) for name, group in
                                  (("previous", old), ("unseen", unseen), ("all", keys))}
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--write", action="store_true")
    args = cli.parse_args()
    result = evaluate(HERE / "evidence")
    text = json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n"
    if args.write:
        (HERE / "results.json").write_text(text)
    elif (HERE / "results.json").read_text() != text:
        raise SystemExit("standard-clock results differ from the verified receipts")
    print(json.dumps({k: v["coverage"] for k,v in result.get("methods", {}).items()} if result["complete"] else result["hosts"],
                     indent=2))
