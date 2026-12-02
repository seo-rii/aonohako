"""Reconstruct the fixed Milan CPU estimates from both sealed native journals."""
import argparse
from collections import defaultdict
from fractions import Fraction
import gzip
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import tarfile

HERE = Path(__file__).resolve().parent
EVIDENCE = HERE / "evidence"
FREEZE = "395e86478589192632716761632d51fadb9c82d8"
REGISTRATION = "29d725b7894338e9bddb78c0b7d8162a96d9d852f7e993b128f63cd1edaa2826"


def read(path):
    return json.loads(path.read_bytes())


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def checked_cases(reg):
    archive = HERE / "panel.tar.gz"
    require(sha256(archive.read_bytes()).hexdigest() == reg["panel_archive_sha256"], "wrong submitted payload")
    with tarfile.open(archive) as tar:
        data = tar.extractfile("panel.json").read()
        require(sha256(data).hexdigest() == reg["panel_sha256"], "wrong panel manifest")
        panel = json.loads(data)
        require(panel["cases"] == reg["cases"] and len(reg["cases"]) == 24, "wrong cases")
        for path, digest in panel["files"].items():
            require(sha256(tar.extractfile(path).read()).hexdigest() == digest, "changed panel member")
        return {c["case"]: tar.extractfile(c["expected"]).read() for c in reg["cases"]}


def observe(folder, reg, outputs, repetitions):
    identity = read(folder / "identity.json")
    require(identity["cpu_model"] == reg["cpu_model"] and identity["affinity"] == [min(identity["available_affinity"])]
            and identity["accounting"] == "linux_wait4_child_user_plus_system_us", "wrong CPU, affinity or clock")
    for key in ("guest_sha256", "panel_sha256", "runtime_sha256", "runtime_versions"):
        require(identity[key] == reg[key], f"changed {key}")
    cases = {c["case"]: c for c in reg["cases"]}
    order = [(k, r) for r in range(repetitions)
             for k in sorted(cases, key=lambda n: sha256(f"managed-milan/{r}/{n}".encode()).digest())]
    times = defaultdict(list)
    with gzip.open(folder / "trials.jsonl.gz", "rt") as f:
        for ordinal, (line, (key, rep)) in enumerate(zip(f, order, strict=True), 1):
            row = json.loads(line)
            case = cases[key]
            require((row["case"], row["rep"], row["ordinal"]) == (key, rep, ordinal), "incomplete schedule")
            require(all(row[k] == value for k, value in identity.items()), "worker changed")
            require(all(row[k] == case[k] for k in ("program_sha256","input_sha256","stdout_sha256"))
                    and row["executable_sha256"] == reg["runtime_sha256"][case["language"]], "changed target or runtime")
            stdout = row["stdout"].encode("ascii")
            require(row["returncode"] == 0 and stdout == outputs[key]
                    and sha256(stdout).hexdigest() == case["stdout_sha256"], "wrong native output")
            require(all(type(row[k]) is int and row[k] >= 0 for k in ("user_ns", "system_ns", "cpu_ns"))
                    and row["cpu_ns"] == row["user_ns"] + row["system_ns"] > 0
                    and row["elapsed_ns"] > 0, "invalid native timing")
            times[key].append(row["cpu_ns"])
    return identity, times


def verify_cloud(reg, identity):
    folder = EVIDENCE / "cloud"
    slots = read(folder / "enrollment.json")
    cleanup = read(folder / "cleanup.json")
    audit = read(folder / "independent-deletion.json")
    decision = read(folder / "outcome.json")
    require(len(slots) in (3,6,9,12) and decision["available"] and decision["placements"] == len(slots)
            and decision["freeze"] == FREEZE and decision["runs"] == 72, "invalid enrollment")
    names, uids, matches = set(), set(), []
    for i, (row, removed, after) in enumerate(zip(slots, cleanup, audit, strict=True)):
        require(i == row["slot"] == removed["slot"] == after["slot"] and row["freeze"] == FREEZE
                and row["absent_before"] and row["unauthenticated_status"] in (401,403), "ineligible service")
        settings = row["settings"]
        require(settings["cpu"] in ("1","1000m") and settings["memory"] == "2Gi" and settings["image"] == reg["image"]
                and settings["max_instances"] == settings["concurrency"] == 1
                and not settings["boost"] and settings["gen"] == "EXECUTION_ENVIRONMENT_GEN2", "unexpected placement")
        require(row["service"] == removed["name"] == after["service"] and row["service"] not in names
                and row["uid"] == removed["uid"] == after["service_uid"] and row["uid"] not in uids, "duplicate service")
        names.add(row["service"])
        uids.add(row["uid"])
        rev, = row["revisions"]
        deleted, = removed["revisions"]
        require(rev["name"] == deleted["name"] == after["revision"]
                and rev["uid"] == deleted["uid"] == after["revision_uid"]
                and rev["name"].split("/")[-3] == row["service"] and rev["uid"] not in uids, "wrong revision")
        uids.add(rev["uid"])
        require(deleted["deleted_http"] == removed["deleted_http"] == after["service_http"]
                == after["revision_http"] == 404, "incomplete deletion")
        if row["cpu_model"] == reg["cpu_model"]:
            matches.append(i)
    require(matches and decision["slot"] == matches[0] and len(slots) == (matches[0] // 3 + 1) * 3,
            "did not adopt first matching worker")
    selected = slots[matches[0]]
    require(identity["service"] == selected["service"] and identity["revision"] == selected["revisions"][0]["name"].split("/")[-1]
            and identity["instance_uuid"] == decision["uuid"], "different selected worker")
    return decision["slot"], len(slots)


def verify_gce(reg, identity):
    folder = EVIDENCE / "gce"
    platform = read(folder / "platform.json")
    deleted = read(folder / "cleanup.json")
    independent = read(folder / "independent-audit.json")
    require(independent["freeze"] == FREEZE and independent["registration_sha256"] == REGISTRATION
            and independent["cases"] == 24 and independent["rows"] == 168 and independent["unique_inputs"] == 6
            and independent["private_key_removed"] and independent["second_deletion_check"] == {"disks":404, "instances":404}
            and independent["identity_sha256"] == sha256((folder/"identity.json").read_bytes()).hexdigest()
            and independent["trials_sha256"] == sha256(gzip.decompress((folder/"trials.jsonl.gz").read_bytes())).hexdigest(),
            "incomplete independent reference audit")
    require(platform["source"] == FREEZE and platform["registration_sha256"] == REGISTRATION
            and platform["cpu_platform"] == "AMD Milan" and platform["machine_type"] == "n2d-standard-4"
            and platform["threads_per_core"] == 1 and identity["available_affinity"] == identity["affinity"] == [1]
            and not identity["service"] and identity["revision"], "wrong reference placement")
    require(platform["image_id"] == "2250282185721494505" and not platform["external_ip"]
            and not platform["service_account"] and platform["disk_auto_delete"]
            and platform["oci_source_manifest_sha256"] == reg["image"].split("@sha256:")[1]
            and platform["oci_verified_blobs"] == 51, "different reference boot")
    require(platform["instance_id"] == deleted["instance"] and platform["disk_id"] == deleted["disk"]
            and platform["name"] == deleted["name"] and deleted["instance_http"] == deleted["boot_disk_http"] == 404,
            "reference resources not verified deleted")


def evaluate():
    for name, expected in read(EVIDENCE / "manifest.json").items():
        require(sha256((EVIDENCE / name).read_bytes()).hexdigest() == expected, "changed evidence file")
    raw = (HERE / "registration.json").read_bytes()
    require(sha256(raw).hexdigest() == REGISTRATION, "changed protocol")
    reg = json.loads(raw)
    outputs = checked_cases(reg)
    cloud, ctime = observe(EVIDENCE / "cloud", reg, outputs, reg["cloud_repetitions"])
    gce, gtime = observe(EVIDENCE / "gce", reg, outputs, reg["gce_repetitions"])
    slot, n = verify_cloud(reg, cloud)
    verify_gce(reg, gce)
    require(gce["instance_uuid"] != cloud["instance_uuid"], "same worker in candidate and reference")
    scale = Fraction(*reg["fixed_scale"])
    tolerance = Fraction(*reg["target_fraction"])
    rows = {}
    for case in reg["cases"]:
        k = case["case"]
        native = median(gtime[k])
        raw_median = median(ctime[k])
        estimate = raw_median * scale
        error = estimate / native - 1
        rows[k] = dict(language=case["language"], cloud_median_ns=raw_median, gce_median_ns=native,
                       estimate_ns=estimate.as_integer_ratio(), relative_error=float(error),
                       within_30=abs(error) <= tolerance)
    def summary(keys):
        keys = list(keys)
        return dict(within_30=sum(rows[k]["within_30"] for k in keys), total=len(keys),
                    lowest=min(keys,key=lambda k:rows[k]["relative_error"]), highest=max(keys,key=lambda k:rows[k]["relative_error"]))
    return dict(scale=scale.as_integer_ratio(), selected_slot=slot, enrolled=n, cases=rows, overall=summary(rows),
                by_runtime={lang:summary(k for k in rows if rows[k]["language"]==lang) for lang in sorted(reg["runtime_sha256"])},
                cloud_runs=sum(map(len,ctime.values())), gce_runs=sum(map(len,gtime.values())),
                qualifies=all(r["within_30"] for r in rows.values()))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--write", action="store_true")
    args = cli.parse_args()
    result = json.dumps(evaluate(), indent=2, sort_keys=True, allow_nan=False) + "\n"
    path = HERE / "results.json"
    if args.write:
        path.write_text(result)
    elif result != path.read_text():
        raise SystemExit("stored Milan comparison differs from native receipts")
    print("Verified all 240 native timings, outputs, enrollment and deletion receipts.")
