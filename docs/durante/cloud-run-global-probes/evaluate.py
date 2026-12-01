"""Verify the collection and replay the common probe clock on all blind targets."""
import argparse
from collections import defaultdict
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import sys

from clock_model import calibrate, estimate

HERE = Path(__file__).resolve().parent
MANAGED = HERE.parent / "cloud-run-managed-clock"
COMMON = HERE.parent / "cloud-run-common-clock"
sys.path.append(str(MANAGED))
from score import journal, series

FREEZE = "3a5d88fd55f080cbc5ba3776c86bb408a4cecd49"
REGISTRATION = "decc9f06ba580586af162f509b36ed9f9f76454a051901253f6915beffe97324"


def file_digest(path):
    return sha256(path.read_bytes()).hexdigest()


def verify_registration(reg):
    controls, holdouts = reg["control_keys"], reg["holdout_keys"]
    cases = {r["case"]:r for r in reg["cases"]}
    old = json.loads((MANAGED/"registration.json").read_bytes())
    known = {r["case"]: r for r in old["cases"] if r["problem"] in ("rank", "walk")}
    if (set(known) != set(controls) or len(controls) != 24 or len(holdouts) != 36
            or len(cases) != 60 or set(cases) != set(controls + holdouts)
            or any(cases[name] != row for name, row in known.items())):
        raise ValueError("different reference probes or target panels")
    if {cases[k]["program_sha256"] for k in controls} & {cases[k]["program_sha256"] for k in holdouts}:
        raise ValueError("a target program was used to calibrate the clock")
    for schedule in reg["orders"].values():
        targets_started = False
        for case, _ in schedule:
            if case in holdouts:
                targets_started = True
            elif targets_started:
                raise ValueError("calibration continued after holdouts started")


def check_cloud(root, phase, reg, freeze, registration_sha, guest_path):
    identity, _, journal_sha = series(root, phase, reg)
    cloud = json.loads((root/"cloud.json").read_bytes())
    expected = dict(archive_sha256=reg["payload_sha256"], image=reg["image"], project="hancomac",
                    runtime_bundle_sha256=reg["runtime_bundle_sha256"], registration_sha256=registration_sha,
                    frozen_commit=freeze, rows=len(reg["orders"][phase]), journal_sha256=journal_sha,
                    identity_sha256=file_digest(root/"identity.json"), service=identity["service"])
    if phase == "gce":
        expected.update(instance_http=404, boot_disk_http=404, machine_type="n2d-standard-4",
                        cpu_platform="AMD Milan", threads_per_core=1, pinned_cpu=1, cpu_thread_siblings_list="1",
                        zone="asia-northeast3-a", boot_image_id="2250282185721494505", key_removed=True,
                        external_ip=False, service_account=False, disk_auto_delete=True, boot_id=identity["revision"])
        if (not cloud.get("instance_id") or not cloud.get("disk_id")
                or not cloud.get("local_hostname_lookup")
                or not all(v.startswith("127.0.1.1") for v in cloud["local_hostname_lookup"].values())):
            raise ValueError("unverified reference placement or hostname resolution")
    else:
        expected.update(phase=phase, region=reg["region"], revision=identity["revision"], deleted_http=404,
                        public_invoker=False, bootstrap_sha256=file_digest(COMMON/"bootstrap.py"),
                        runtime_bootstrap_sha256=file_digest(MANAGED/"runtime_bootstrap.py"))
        settings = cloud["settings"]
        if (settings["cpu"] not in ("1", "1000m") or settings["concurrency"] != 1 or settings["max_instances"] != 1
                or settings["gen2"] is not True or settings["startup_cpu_boost"] or cloud["unauthenticated_status"] not in (401, 403)):
            raise ValueError(f"different service settings at {phase}")
    if any(cloud.get(k) != v for k, v in expected.items()):
        raise ValueError(f"unmatched deployment receipts at {phase}")
    if (identity["affinity"] != [min(identity["available_affinity"])] or (phase == "gce" and identity["affinity"] != [1])
            or identity["guest_sha256"] != file_digest(guest_path)
            or identity["managed_guest_sha256"] != file_digest(MANAGED/"guest.py")
            or identity["native_guest_sha256"] != file_digest(COMMON/"guest.py")):
        raise ValueError(f"unverified guest or CPU affinity at {phase}")
    samples = defaultdict(list)
    for line in journal(root).splitlines():
        row = json.loads(line)
        if row["elapsed_ns"] <= 0:
            raise ValueError("invalid clock duration")
        samples[row["case"]].append(row["cpu_ns"])
    return identity, samples, cloud


def read_all(root):
    if file_digest(HERE/"registration.json") != REGISTRATION:
        raise ValueError("different public registration")
    reg = json.loads((HERE/"registration.json").read_bytes())
    verify_registration(reg)
    return read_workers(root, reg, FREEZE, REGISTRATION, HERE/"guest.py")


def read_workers(root, reg, freeze, registration_sha, guest_path):
    """Check provenance, runtime and CPU times on the reference and all twelve workers."""
    ref_id, reference, _ = check_cloud(root/"gce", "gce", reg, freeze, registration_sha, guest_path)
    workers, identities = [], []
    used = {ref_id["instance_uuid"], ref_id["service"], ref_id["revision"]}
    for slot in range(12):
        phase = f"h{slot}"
        identity, times, cloud = check_cloud(root/phase, phase, reg, freeze, registration_sha, guest_path)
        unique = [identity[k] for k in ("service", "revision", "instance_uuid")] + [cloud["service_uid"], cloud["revision_uid"]]
        if not all(unique) or set(unique) & used or len(set(unique)) != len(unique):
            raise ValueError(f"duplicate worker resource at {phase}")
        used.update(unique)
        if any(identity[k] != ref_id[k] for k in ("runtime_sha256", "runtime_versions", "accounting")):
            raise ValueError(f"different runtime at {phase}")
        workers.append(times)
        identities.append(identity)
    return reg, reference, workers, identities


def prices(reg, reference, workers, calibration_reference=None):
    controls = reg["control_keys"]
    calibration_reference = reference if calibration_reference is None else calibration_reference
    ranked = calibrate([calibration_reference[k] for k in controls],
                       [[w[k] for k in controls] for w in workers])
    scales = {p.slot: p.scale for p in ranked}
    selected = [p.slot for p in ranked[:5]]
    policies = defaultdict(dict)
    for case in reg["holdout_keys"]:
        samples = {i: w[case] for i, w in enumerate(workers)}
        predictions = {name:estimate(ranked, samples, count) for name,count in (("primary",5),("top3",3),("all12",12))}
        predictions["constant"] = Fraction(183855269,261566250) * median(median(samples[i]) for i in selected)
        predictions["first5"] = median(scales[i]*median(samples[i]) for i in range(5))
        truth = median(reference[case])
        for method, prediction in predictions.items():
            error = (prediction - truth) / truth
            policies[method][case] = dict(exact_ns=list(prediction.as_integer_ratio()), reference_ns=truth,
                                          relative_error=float(error), within_30=abs(error)<=Fraction(3,10))
    output = {}
    for method, cases in policies.items():
        errors = {c:r["relative_error"] for c,r in cases.items()}
        worst = max(errors,key=lambda c:abs(errors[c]))
        output[method] = dict(cases=cases, within_30=sum(r["within_30"] for r in cases.values()),
                              total=len(cases), worst_case=worst, worst_signed_error=errors[worst],
                              median_absolute_error=median(abs(e) for e in errors.values()))
    return dict(workers=[dict(slot=p.slot, scale=p.scale.as_integer_ratio(), dispersion=p.dispersion.as_integer_ratio())
                         for p in ranked], selected=selected, policies=output)


def evaluate(root):
    reg, reference, workers, identities = read_all(root)
    result = prices(reg, reference, workers)
    primary = result["policies"]["primary"]
    result.update(primary_passed=primary["within_30"] == primary["total"] == 36,
                  placements=[i["cpu_model"] for i in identities], cloud_runs=2160, gce_runs=420)
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--evidence", type=Path, default=HERE/"evidence")
    cli.add_argument("--write", action="store_true")
    args = cli.parse_args()
    out = json.dumps(evaluate(args.evidence), indent=2, sort_keys=True) + "\n"
    if args.write:
        (HERE/"results.json").write_text(out)
    elif out != (HERE/"results.json").read_text():
        raise SystemExit("reported times differ")
    print("Verified the public registration, every deployment, output and CPU sample, and the fleet clock.")
