"""Check a single shared CPU conversion under each preregistered placement and affinity policy."""
import argparse
from collections import defaultdict
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import sys

from plan import plan

HERE = Path(__file__).resolve().parent
MANAGED = HERE.parent / "cloud-run-managed-clock"
sys.path.insert(0, str(MANAGED))
import score as previous

FREEZE = "e4aecde3b61abb4c197a8fb670227f985a2dcea8"
REGISTRATION = "e985509e425ed8064ff2cba4753e77eaf91a0e66eec0dc3cc8a2b1d8a2ec5c32"
MODES = ("default", "single")


def inventory_gate(models, registered):
    count = len(models)
    batch = registered["batch_size"]
    limit = registered["max_placements"]
    needed = registered["min_exact_matches"]
    label = registered["cpu_model"]
    if count > limit or count % batch or (count < limit and models.count(label) < needed):
        raise ValueError("placement inventory stopped before a complete registered boundary")
    if any(models[:end].count(label) >= needed for end in range(batch, count, batch)):
        raise ValueError("placements continued after reaching the registered stopping boundary")
    return models.count(label) >= needed


def cpu_medians(identity, rows, schedule, cases):
    mask = identity["affinity"]
    if (not isinstance(mask, list) or not mask or any(type(cpu) is not int or cpu < 0 for cpu in mask)
            or mask != sorted(set(mask))):
        raise ValueError("invalid initial scheduling mask")
    if len(rows) != 360 or len(rows) != len(schedule):
        raise ValueError("incomplete paired-affinity journal")
    grouped = defaultdict(dict)
    for ordinal, (row, (name, rep, mode)) in enumerate(zip(rows, schedule), 1):
        case = cases[name]
        expected_mask = mask if mode == "default" else [mask[0]]
        if ((row["case"], row["rep"], row["mode"], row["ordinal"]) != (name, rep, mode, ordinal)
                or row["launch_affinity"] != expected_mask or any(type(cpu) is not int for cpu in row["launch_affinity"])
                or mode not in MODES or any(row[k] != v for k, v in identity.items())):
            raise ValueError(f"incorrect trial identity, mode or launch mask at {ordinal}")
        if (any(row[k] != case[k] for k in ("input_sha256", "program_sha256", "stdout_sha256"))
                or row["executable_sha256"] != identity["runtime_sha256"][case["language"]]
                or row["returncode"] != 0 or row["accounting"] != "linux_wait4_child_user_plus_system_us"
                or any(type(row[k]) is not int or row[k] < 0 for k in ("user_ns", "system_ns", "cpu_ns"))
                or row["cpu_ns"] != row["user_ns"] + row["system_ns"] or not row["cpu_ns"] or row["elapsed_ns"] <= 0):
            raise ValueError(f"invalid native completion at {ordinal}")
        if rep in grouped[mode, name]:
            raise ValueError("duplicate mode/case repetition")
        grouped[mode, name][rep] = row["cpu_ns"]
    if (set(grouped) != {(mode, case) for mode in MODES for case in cases}
            or any(set(reps) != {0, 1, 2} for reps in grouped.values())):
        raise ValueError("missing mode/case/repetition")
    return {mode: {case: median(grouped[mode, case].values()) for case in cases} for mode in MODES}


def verify_host(folder, reg, reference_identity, previous_ids, cases):
    phase = folder.name
    ident_bytes = (folder / "identity.json").read_bytes()
    ident = json.loads(ident_bytes)
    raw = previous.journal(folder)
    cloud = previous.read_json(folder / "cloud.json")
    expected = dict(phase=phase, frozen_commit=FREEZE, registration_sha256=REGISTRATION, project="hancomac",
                    region=reg["region"], image=reg["image"], archive_sha256=reg["payload_sha256"],
                    bootstrap_sha256=reg["bootstrap_sha256"], affinity_guest_sha256=reg["affinity_guest_sha256"],
                    runtime_bundle_sha256=reg["runtime_bundle_sha256"], deleted_http=404, public_invoker=False,
                    service=ident["service"], revision=ident["revision"], identity_sha256=sha256(ident_bytes).hexdigest(),
                    journal_sha256=sha256(raw).hexdigest(), rows=360)
    settings = cloud["settings"]
    if (any(cloud.get(k) != value for k, value in expected.items()) or cloud["unauthenticated_status"] not in (401, 403)
            or settings["cpu"] not in ("1", "1000m") or settings["concurrency"] != 1 or settings["max_instances"] != 1
            or settings["gen2"] is not True or settings["startup_cpu_boost"] is not False):
        raise ValueError(f"incorrect deployment, evidence or cleanup at {phase}")
    if (not ident["cpu_model"] or ident["affinity_guest_sha256"] != reg["affinity_guest_sha256"]
            or any(ident[k] != reference_identity[k] for k in ("guest_sha256", "native_guest_sha256", "runtime_sha256",
                                                                "runtime_versions", "panel_sha256", "accounting"))):
        raise ValueError(f"runtime or panel differs from pinned reference at {phase}")
    new_ids = (ident["instance_uuid"], ident["service"], ident["revision"], cloud["service_uid"], cloud["revision_uid"])
    if not all(new_ids) or len(set(new_ids)) != len(new_ids) or previous_ids.intersection(new_ids):
        raise ValueError(f"reused service, revision or measuring instance at {phase}")
    previous_ids.update(new_ids)
    return ident, cpu_medians(ident, list(map(json.loads, raw.splitlines())), reg["orders"][phase], cases)


def summarize(rows, key):
    if not rows:
        return dict(total=0, within_30=0, passed=None)
    worst = max(rows, key=lambda r: abs(r[key]))
    inside = sum(abs(r[key]) <= Fraction(3, 10) for r in rows)
    return dict(total=len(rows), within_30=inside, passed=inside == len(rows),
                median_absolute_error=median(abs(r[key]) for r in rows),
                worst=dict(host=worst["host"], case=worst["case"], raw_cpu_ns=worst["raw_cpu_ns"],
                           estimated_ns=worst["estimated_ns"] if key == "scaled_error" else worst["raw_cpu_ns"],
                           reference_ns=worst["reference_ns"], relative_error=worst[key]))


def policy(rows, languages):
    result = {}
    for method, key in (("raw", "raw_error"), ("scaled", "scaled_error")):
        result[method] = dict(overall=summarize(rows, key),
                              by_language={lang: summarize([r for r in rows if r["language"] == lang], key) for lang in languages},
                              by_host={host: summarize([r for r in rows if r["host"] == host], key)
                                       for host in sorted({r["host"] for r in rows})})
    return result


def per_worker_lower_bounds(rows):
    """Smallest worst error any single multiplier could attain on each worker."""
    groups = defaultdict(list)
    for row in rows:
        groups[row["mode"], row["host"]].append(Fraction(row["raw_cpu_ns"], row["reference_ns"]))
    bounds = defaultdict(dict)
    for (mode, host), ratios in sorted(groups.items()):
        low, high = min(ratios), max(ratios)
        # Equal error at the smallest and largest ratio gives the minimax price.
        bounds[mode][host] = (high - low) / (high + low)
    return dict(bounds)


def evaluate(root=HERE / "evidence"):
    data = (HERE / "registration.json").read_bytes()
    reg = json.loads(data)
    if sha256(data).hexdigest() != REGISTRATION or reg != plan():
        raise ValueError("registration differs from frozen cases, schedules or guest")
    prior = MANAGED / "evidence"
    previous_result = previous.score(prior)
    reference = previous_result["reference_median_ns"]
    ref_identity = previous.read_json(prior / "gce/identity.json")
    if reg["cpu_model"] != previous_result["reference_cpu"]:
        raise ValueError("reference CPU model differs from registered label")
    ids = {ref_identity["instance_uuid"], ref_identity["service"], ref_identity["revision"]}
    for host in previous_result["placements"]:
        old_id = previous.read_json(prior / host / "identity.json")
        old_cloud = previous.read_json(prior / host / "cloud.json")
        ids.update([old_id["instance_uuid"], old_id["service"], old_id["revision"], old_cloud["service_uid"], old_cloud["revision_uid"]])
    phases = [f"h{i}" for i in range(reg["max_placements"]) if (root / f"h{i}").is_dir()]
    if phases != [f"h{i}" for i in range(len(phases))] or set(phases) != {p.name for p in root.glob("h[0-9]*")}:
        raise ValueError("noncontiguous enrolled worker phases")
    cases = {r["case"]: r for r in reg["cases"]}
    langs = sorted({r["language"] for r in reg["cases"]})
    scale = Fraction(*reg["common_scale"])
    rows = []
    inventory = {}
    for phase in phases:
        ident, values = verify_host(root / phase, reg, ref_identity, ids, cases)
        inventory[phase] = dict(cpu_model=ident["cpu_model"], affinity=ident["affinity"])
        for mode in MODES:
            for name, raw in values[mode].items():
                target = reference[name]
                price = raw * scale
                rows.append(dict(case=name, host=phase, language=cases[name]["language"], mode=mode,
                                 raw_cpu_ns=raw, reference_ns=target, estimated_ns=price,
                                 raw_error=Fraction(raw - target, target), scaled_error=(price - target) / target))
    coverage = inventory_gate([info["cpu_model"] for info in inventory.values()], reg)
    matching = [host for host, info in inventory.items() if info["cpu_model"] == reg["cpu_model"]]
    groups = {}
    for name, hosts in (("matching", matching), ("all_hosts", phases)):
        groups[name] = {mode: policy([r for r in rows if r["host"] in hosts and r["mode"] == mode], langs) for mode in MODES}
    primary = groups["matching"]["default"]["scaled"]["overall"]
    return dict(coverage_passed=coverage, observed_primary_accuracy_passed=primary["passed"],
                primary_passed=coverage and primary["passed"] is True, placements=inventory, matching=matching,
                target_cpu=reg["cpu_model"], common_scale=reg["common_scale"], measurements=len(rows) * 3,
                policies=groups, observations=rows, per_worker_error_lower_bounds=per_worker_lower_bounds(rows))


def as_decimal(value):
    if isinstance(value, Fraction):
        return float(value)
    raise TypeError(f"cannot encode {type(value).__name__}")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--evidence", type=Path, default=HERE / "evidence")
    cli.add_argument("--write", action="store_true")
    args = cli.parse_args()
    encoded = json.dumps(evaluate(args.evidence), indent=2, sort_keys=True, default=as_decimal) + "\n"
    output = HERE / "results.json"
    if args.write:
        output.write_text(encoded)
    elif output.read_text() != encoded:
        raise SystemExit("recorded affinity results differ from the evidence")
    print("Verified paired CPU affinity measurements and all registered policies.")
