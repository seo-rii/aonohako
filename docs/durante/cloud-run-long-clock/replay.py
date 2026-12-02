"""Check the enrollment and reference journals and calculate the fixed fleet clock."""
import argparse
from collections import Counter, defaultdict
from fractions import Fraction
import gzip
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
from statistics import median
import sys

HERE = Path(__file__).resolve().parent
FROZEN = "7cf266ac597a3083856745610ef758f575806829"
REGISTRATION = "2a10b48815d410a198d0932bb95fc84b8fbbe17eb13bda8d6ad33a5c2a9b352a"
MARGIN = Fraction(3, 10)
sys.path.insert(0, str(HERE.parent / "cloud-run-probe-fleets"))
from export_reference import ORIGINAL, export_reference
sys.path.insert(0, str(ORIGINAL))
from clock_model import calibrate
from cpu_components import fit as fit_cpu_components


def read(path):
    return json.loads(path.read_bytes())


def require(condition, message):
    if not condition:
        raise ValueError(message)


def observations(folder, phase, reg, cases):
    ident = read(folder / "identity.json")
    raw = gzip.decompress((folder / "trials.jsonl.gz").read_bytes())
    matching = ("runtime_sha256", "runtime_versions", "panel_sha256", "guest_sha256", "native_guest_sha256", "managed_guest_sha256")
    require(all(ident[k] == reg[k] for k in matching) and ident["accounting"] == "linux_wait4_child_user_plus_system_us",
            f"{phase}: runtime or panel mismatch")
    require(ident["instance_uuid"] and ident["affinity"] == [min(ident["available_affinity"])], f"{phase}: worker identity or affinity")
    targets = [k for k in cases if k not in reg["controls"]]
    reps = 7 if phase == "gce" else 3
    order = list(map(tuple, reg["orders"][phase]))
    expected = targets if phase == "gce" else list(cases)
    require(Counter(order) == Counter(product(expected, range(reps))), f"{phase}: duplicate or missing registration")
    if phase != "gce":
        require(all(k in reg["controls"] for k, _ in order[:72]), f"{phase}: submission before calibration")
    samples = defaultdict(list)
    for ordinal, (line, (key, rep)) in enumerate(zip(raw.splitlines(), order, strict=True), 1):
        row = json.loads(line)
        case = cases[key]
        lang = case.get("language") or case["runtime"]
        require((row["case"], row["rep"], row["ordinal"]) == (key, rep, ordinal)
                and all(row[k] == v for k, v in ident.items()), f"{phase}: receipt order or identity changed")
        require(all(row[k] == case[k] for k in ("input_sha256", "program_sha256", "stdout_sha256"))
                and row["executable_sha256"] == ident["runtime_sha256"][lang] and row["returncode"] == 0,
                f"{phase}: different submission, output or runtime for {key}")
        require(all(type(row[k]) is int and row[k] >= 0 for k in ("user_ns", "system_ns", "cpu_ns", "elapsed_ns"))
                and row["elapsed_ns"] > 0 and row["cpu_ns"] == row["user_ns"] + row["system_ns"] > 0,
                f"{phase}: invalid process CPU time")
        samples[key].append((row["user_ns"], row["system_ns"]))
    return ident, samples, sha256(raw).hexdigest()


def check_cloud(folder, slot, ident, digest, reg, deletion):
    receipt = read(folder / "cloud.json")
    rev, = receipt["revisions"]
    require(receipt["freeze"] == FROZEN and receipt["slot"] == slot and receipt["absent_before"]
            and receipt["unauthenticated_status"] in (401, 403) and receipt["rows"] == 96
            and receipt["service"] == ident["service"] and rev["name"].endswith("/revisions/" + ident["revision"])
            and receipt["panel_sha256"] == reg["payload_sha256"] and receipt["image"] == reg["image"]
            and receipt["runtime_bundle_sha256"] == reg["runtime_bundle_sha256"]
            and receipt["identity_sha256"] == sha256((folder / "identity.json").read_bytes()).hexdigest()
            and receipt["journal_sha256"] == digest, "Cloud Run provenance differs")
    require(receipt["settings"] == dict(cpu=receipt["settings"]["cpu"], memory="2Gi", cpu_idle=True,
                                       startup_cpu_boost=False, gen2=True, max_instances=1, concurrency=1)
            and receipt["settings"]["cpu"] in ("1", "1000m"), "Cloud Run configuration differs")
    require(rev["deleted_http"] == receipt["deleted_http"] == 404
            and deletion == dict(slot=slot, service=receipt["service"], revision=rev["name"], service_http=404, revision_http=404),
            "Cloud Run deletion differs")
    return ident["instance_uuid"], receipt["service"], receipt["uid"], rev["name"], rev["uid"]


def summarize(estimate, truth):
    error = estimate / truth - 1
    return dict(estimate_ns=estimate.as_integer_ratio(), signed_error=float(error), within_30=abs(error) <= MARGIN)


def evaluate(evidence):
    require(sha256((HERE / "registration.json").read_bytes()).hexdigest() == REGISTRATION, "registration changed")
    reg = read(HERE / "registration.json")
    cases = {c["case"]: c for c in reg["control_cases"] + reg["targets"]}
    require(len(cases) == 32 and len(reg["controls"]) == 24 and len(reg["targets"]) == 8, "different panel")
    fixed = export_reference(ORIGINAL)
    require(fixed["control_keys"] == reg["controls"] and read(ORIGINAL / "evidence/gce/cloud.json")["journal_sha256"]
            == reg["boot_reference_journal_sha256"], "different Milan probe reference")
    ref_id, truth, ref_digest = observations(evidence / "gce", "gce", reg, cases)
    audit = read(evidence / "gce/audit.json")
    native_medians = {key: median(u + s for u, s in rows) for key, rows in truth.items()}
    require(audit["freeze"] == FROZEN and audit["registration_sha256"] == REGISTRATION
            and audit["trials_sha256"] == ref_digest
            and audit["identity_sha256"] == sha256((evidence / "gce/identity.json").read_bytes()).hexdigest()
            and audit["rows"] == sum(map(len, truth.values())) == 56 and audit["cases"] == len(truth) == 8
            and audit["unique_inputs"] == len({cases[key]["input_sha256"] for key in truth})
            and audit["median_ns"] == native_medians and audit["private_key_removed"] is True
            and audit["second_deletion_check"] == {"instances": 404, "disks": 404},
            "GCE reference audit differs from the registered launches or cleanup")
    platform = read(evidence / "gce/platform.json")
    cleanup = read(evidence / "gce/cleanup.json")
    require(ref_id["available_affinity"] == [1] and ref_id["cpu_model"] == "AMD EPYC 7B13"
            and platform["source"] == FROZEN and platform["registration_sha256"] == REGISTRATION
            and platform["cpu_platform"] == "AMD Milan" and platform["threads_per_core"] == 1
            and platform["machine_type"] == "n2d-standard-4" and platform["disk_auto_delete"]
            and platform["oci_source_manifest_sha256"] == reg["image"].split("@sha256:")[1]
            and cleanup == dict(name=platform["name"], instance=platform["instance_id"], disk=platform["disk_id"],
                                instance_http=404, boot_disk_http=404), "pinned reference provenance or removal")
    workers, models = [], []
    seen = {ref_id["instance_uuid"]}
    deleted = read(evidence / "independent-deletion.json")
    require(len(deleted) == 5, "missing independent deletion receipts")
    for slot in range(5):
        phase = f"h{slot}"
        folder = evidence / phase
        ident, samples, digest = observations(folder, phase, reg, cases)
        ids = check_cloud(folder, slot, ident, digest, reg, deleted[slot])
        require(all(ids) and len(set(ids)) == len(ids) and not seen.intersection(ids), "reused worker")
        seen.update(ids)
        workers.append(samples)
        models.append(ident["cpu_model"])
    probes = [[[u + s for u, s in worker[k]] for k in reg["controls"]] for worker in workers]
    scales = [p.scale for p in calibrate(fixed["reference"], probes, selection="enrolled")]
    fixed_medians = [median(times) for times in fixed["reference"]]
    component_weights = [fit_cpu_components([worker[k] for k in reg["controls"]], fixed_medians, scale)
                         for worker, scale in zip(workers, scales, strict=True)]
    rows = {}
    for key, samples in truth.items():
        raw = [median(u + s for u, s in worker[key]) for worker in workers]
        ranked = sorted(s * v for s, v in zip(scales, raw, strict=True))
        component_times = [median(a * u + b * s for u, s in worker[key])
                           for (a, b), worker in zip(component_weights, workers, strict=True)]
        reference_samples = [u + s for u, s in samples]
        reference = median(reference_samples)
        row = dict(reference_ns=reference, reference_range_ns=[min(reference_samples), max(reference_samples)], cloud_medians_ns=raw,
                   rank2=summarize(ranked[1], reference), rank3=summarize(ranked[2], reference),
                   components=summarize(median(component_times), reference))
        row["rank2"]["pinned_samples_within_30"] = sum(abs(ranked[1] / sample - 1) <= MARGIN for sample in reference_samples)
        if "AMD EPYC 7B13" in models:
            row["matched"] = summarize(Fraction(183855269, 261566250) * raw[models.index("AMD EPYC 7B13")], reference)
        rows[key] = row
    summary = {}
    for method in ("rank2", "rank3", "matched", "components"):
        if all(method in r for r in rows.values()):
            worst = max(rows, key=lambda k: abs(rows[k][method]["signed_error"]))
            summary[method] = dict(within_30=sum(r[method]["within_30"] for r in rows.values()), total=len(rows),
                                   worst_case=worst, worst_error=rows[worst][method]["signed_error"])
    ratios = [Fraction(*r["rank2"]["estimate_ns"]) / r["reference_ns"] for r in rows.values()]
    minimax = (max(ratios) - min(ratios)) / (max(ratios) + min(ratios))
    return dict(rank2_best_global_rescaling_error=float(minimax), cpu_models=models, worker_scales=[s.as_integer_ratio() for s in scales], results=rows, summary=summary)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--write", action="store_true")
    args = cli.parse_args()
    findings = evaluate(HERE / "evidence")
    result = json.dumps(findings, sort_keys=True, indent=2, allow_nan=False) + "\n"
    if args.write:
        (HERE / "results.json").write_text(result)
    elif (HERE / "results.json").read_text() != result:
        raise SystemExit("recorded scores differ from the native receipts")
    print(json.dumps(findings["summary"], indent=2))
