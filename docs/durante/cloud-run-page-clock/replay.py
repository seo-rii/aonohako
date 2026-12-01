"""Verify the paired native receipts and reproduce every registered global-clock comparison."""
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
sys.path.insert(0, str(HERE.parent / "cloud-run-probe-fleets"))
from export_reference import ORIGINAL, export_reference
sys.path.insert(0, str(ORIGINAL))
from clock_model import calibrate

FREEZE = "d2fb64e5903a7e90583f0d34a48927c52969d17f"
REG_SHA = "298cc709ffe6f76ab3ed359719b026bb77665a8692b0bf07d46385ae3078f8a3"
POLICIES = ("default", "off")
IDENTITY_KEYS = ("runtime_sha256", "runtime_versions", "panel_sha256", "guest_sha256", "long_guest_sha256",
                 "native_guest_sha256", "managed_guest_sha256", "trial_sha256")
METRICS = ("cpu_ns", "user_ns", "system_ns", "minor_faults", "major_faults", "peak_rss_kib")


def read(path):
    return json.loads(path.read_bytes())


def digest(raw):
    return sha256(raw).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def observations(folder, phase, reg, cases, *, extra_identity=()):
    identity = read(folder / "identity.json")
    raw = gzip.decompress((folder / "trials.jsonl.gz").read_bytes())
    require(all(identity[k] == reg[k] for k in (*IDENTITY_KEYS, *extra_identity))
            and identity["accounting"] == "linux_wait4_child_user_plus_system_us"
            and identity["instance_uuid"] and identity["affinity"] == [min(identity["available_affinity"])],
            f"{phase} has different runtime, trial, clock or affinity")
    require(set(identity["page_settings"]) == {"enabled", "defrag", "hpage_pmd_size", "proc_thp_enabled"}
            and type(identity["policy_supported"]) is bool, f"{phase} lacks page policy metadata")
    repeats = 7 if phase == "gce" else 3
    order = [tuple(r) for r in reg["orders"][phase]]
    require(Counter(order) == Counter(product(cases, range(repeats), POLICIES))
            and all(k in reg["controls"] for k, _, _ in order[:2 * repeats * len(reg["controls"])]),
            f"{phase} has incomplete registration or late calibration")
    groups = defaultdict(list)
    if not identity["policy_supported"]:
        require(not raw and identity["policy_error"], f"{phase} ran with unverified policy")
        return identity, groups, digest(raw)
    inherited = identity["inherited_thp_disable"]
    require(type(inherited) is int and inherited in (0, 1, 3) and identity["policy_error"] is None,
            f"{phase} has inconsistent policy metadata")
    for pos, (line, (key, rep, policy)) in enumerate(zip(raw.splitlines(), order, strict=True), 1):
        row = json.loads(line)
        case = cases[key]
        require((row["case"], row["rep"], row["policy"], row["ordinal"], row["request_key"]) ==
                (key, rep, policy, pos, f"{policy}/{key}") and all(row[k] == v for k, v in identity.items()),
                f"{phase} mismatched receipt or identity at {pos}")
        require(type(row["effective_thp_disable"]) is int and row["effective_thp_disable"] == (1 if policy == "off" else inherited)
                and all(row[k] == case[k] for k in ("input_sha256", "program_sha256", "stdout_sha256"))
                and row["executable_sha256"] == identity["runtime_sha256"][case.get("language") or case["runtime"]]
                and row["returncode"] == 0, f"{phase} wrong policy, executable or answer at {pos}")
        require(all(type(row[k]) is int and row[k] >= 0 for k in (*METRICS, "elapsed_ns"))
                and row["cpu_ns"] == row["user_ns"] + row["system_ns"] > 0 and row["elapsed_ns"] > 0,
                f"{phase} invalid wait4 values at {pos}")
        groups[policy, key].append(row)
    return identity, groups, digest(raw)


def check_cloud(folder, slot, reg, identity, journal_hash, deletion, *, freeze=FREEZE):
    receipt = read(folder / "cloud.json")
    rev, = receipt["revisions"]
    require(receipt["freeze"] == freeze and receipt["slot"] == slot and receipt["absent_before"] is True
            and receipt["unauthenticated_status"] in (401, 403)
            and receipt["rows"] == (len(reg["orders"][f"h{slot}"]) if identity["policy_supported"] else 0)
            and receipt["policy_supported"] is identity["policy_supported"] and receipt["policy_error"] == identity["policy_error"]
            and receipt["service"] == identity["service"] and rev["name"].endswith("/revisions/" + identity["revision"])
            and receipt["panel_sha256"] == reg["payload_sha256"] and receipt["image"] == reg["image"]
            and receipt["runtime_bundle_sha256"] == reg["runtime_bundle_sha256"]
            and receipt["identity_sha256"] == digest((folder / "identity.json").read_bytes())
            and receipt["journal_sha256"] == journal_hash, f"h{slot} provenance differs")
    settings = receipt["settings"]
    require(settings == dict(cpu=settings["cpu"], memory="2Gi", cpu_idle=True, startup_cpu_boost=False, gen2=True,
                             max_instances=1, concurrency=1) and settings["cpu"] in ("1", "1000m"),
            f"h{slot} configuration differs")
    require(rev["deleted_http"] == receipt["deleted_http"] == 404 and
            deletion == dict(slot=slot, service=receipt["service"], service_uid=receipt["uid"], revision=rev["name"],
                             revision_uid=rev["uid"], service_http=404, revision_http=404),
            f"h{slot} cleanup differs")
    return (receipt["uid"], receipt["service"], rev["name"], rev["uid"], identity["instance_uuid"])


def check_reference(folder, reg, identity, journal_hash, samples, cases, *, freeze=FREEZE, registration_sha=REG_SHA):
    host, cleanup, audit = (read(folder / name) for name in ("platform.json", "cleanup.json", "audit.json"))
    require(host["source"] == freeze and host["registration_sha256"] == registration_sha
            and host["cpu_platform"] == "AMD Milan" and host["threads_per_core"] == 1
            and host["machine_type"] == "n2d-standard-4" and host["disk_auto_delete"] is True
            and host["external_ip"] is False and host["service_account"] is False
            and identity["available_affinity"] == [1] and identity["cpu_model"] == "AMD EPYC 7B13"
            and host["oci_source_manifest_sha256"] == reg["image"].split("@sha256:")[1]
            and identity["revision"] and host["instance_id"] and host["disk_id"], "GCE configuration differs")
    require(cleanup == dict(name=host["name"], instance=host["instance_id"], disk=host["disk_id"], instance_http=404,
                            boot_disk_http=404) and audit["private_key_removed"] is True
            and audit["second_deletion_check"] == dict(disks=404, instances=404), "GCE cleanup differs")
    require(audit["freeze"] == freeze and audit["registration_sha256"] == registration_sha and audit["trials_sha256"] == journal_hash
            and audit["identity_sha256"] == digest((folder / "identity.json").read_bytes())
            and audit["rows"] == (len(reg["orders"]["gce"]) if identity["policy_supported"] else 0)
            and audit["cases"] == len(cases) and audit["unique_inputs"] == len({c["input_sha256"] for c in cases.values()})
            and audit["policy_supported"] is identity["policy_supported"]
            and audit["page_settings"] == identity["page_settings"]
            and audit["inherited_thp_disable"] == identity["inherited_thp_disable"]
            and audit["median_ns"] == {f"{name} / {policy}": median(row["cpu_ns"] for row in group)
                                       for (policy, name), group in samples.items()}, "GCE measurement audit differs")


def times(samples, policy, key):
    return [r["cpu_ns"] for r in samples[policy, key]]


def metrics(samples, policy, key):
    rows = samples[policy, key]
    values = {name: median(r[name] for r in rows) for name in METRICS}
    values["cpu_range_ns"] = [min(r["cpu_ns"] for r in rows), max(r["cpu_ns"] for r in rows)]
    return values


def score(reg, reference, workers, historical):
    methods = {"historical_default": ("default", "default", historical),
               "same_boot_default": ("default", "default", None), "off": ("off", "off", None),
               "off_vs_ordinary": ("off", "default", None)}
    keys = reg["controls"]
    computed = {}
    for name, (policy, reference_policy, old) in methods.items():
        ref_probes = old if old is not None else [times(reference, policy, key) for key in keys]
        probe_sets = [[times(worker, policy, key) for key in keys] for worker in workers]
        scales = [p.scale for p in calibrate(ref_probes, probe_sets, selection="enrolled")]
        rows = {}
        errors = {}
        for case in reg["targets"]:
            key = case["case"]
            total = median(times(reference, reference_policy, key))
            raw = [median(times(worker, policy, key)) for worker in workers]
            estimate = sorted(s * v for s, v in zip(scales, raw, strict=True))[1]
            error = estimate / total - 1
            errors[key] = error
            rows[key] = dict(estimate_ns=estimate.as_integer_ratio(), reference_ns=total, signed_error=float(error),
                             within_30=abs(error) <= Fraction(3, 10))
        worst = max(errors, key=lambda k: abs(errors[k]))
        computed[name] = dict(worker_scales=[s.as_integer_ratio() for s in scales], rows=rows,
                              within_30=sum(r["within_30"] for r in rows.values()), worst_case=worst,
                              worst_error=float(errors[worst]))
    return computed


def evaluate(evidence, *, reg_file=HERE / "registration.json", registration_sha=REG_SHA, freeze=FREEZE, extra_identity=()):
    require(digest(reg_file.read_bytes()) == registration_sha, "different freeze")
    reg = read(reg_file)
    cases = {c["case"]: c for c in reg["control_cases"] + reg["targets"]}
    fixed = export_reference(ORIGINAL)
    require(len(cases) == len(reg["control_cases"]) + len(reg["targets"]) and reg["controls"] == fixed["control_keys"] and
            fixed["source"]["journal_sha256"] == reg["boot_reference_journal_sha256"], "different fixed calibration panel")
    deleted = read(evidence / "independent-deletion.json")
    require(len(deleted) == 5, "missing deletion evidence")
    hosts, samples, seen = {}, {}, set()
    for phase in ("gce", "h0", "h1", "h2", "h3", "h4"):
        folder = evidence / phase
        ident, data, journal_hash = observations(folder, phase, reg, cases, extra_identity=extra_identity)
        if phase == "gce":
            check_reference(folder, reg, ident, journal_hash, data, cases, freeze=freeze, registration_sha=registration_sha)
            ids = (ident["instance_uuid"],)
        else:
            slot = int(phase[1:])
            ids = check_cloud(folder, slot, reg, ident, journal_hash, deleted[slot], freeze=freeze)
        require(all(ids) and len(set(ids)) == len(ids) and not seen.intersection(ids), "reused placement")
        seen.update(ids)
        hosts[phase] = {k: ident[k] for k in ("cpu_model", "kernel", "page_settings", "inherited_thp_disable",
                                                "policy_supported", "policy_error")}
        samples[phase] = data
    result = dict(hosts=hosts, complete=all(h["policy_supported"] for h in hosts.values()))
    if result["complete"]:
        result["methods"] = score(reg, samples["gce"], [samples[f"h{i}"] for i in range(5)], fixed["reference"])
    result["target_medians"] = {
        phase: {case["case"]: {p: metrics(group, p, case["case"]) for p in POLICIES} for case in reg["targets"]}
        for phase, group in samples.items() if hosts[phase]["policy_supported"]}
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--write", action="store_true")
    args = cli.parse_args()
    result = evaluate(HERE / "evidence")
    contents = json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n"
    if args.write:
        (HERE / "results.json").write_text(contents)
    elif (HERE / "results.json").read_text() != contents:
        raise SystemExit("saved results differ")
    print(json.dumps({k: [v["within_30"], v["worst_case"], v["worst_error"]]
                      for k, v in result.get("methods", {}).items()} if result["complete"] else result["hosts"], indent=2))
