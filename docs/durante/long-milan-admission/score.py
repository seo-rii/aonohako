"""Verify the registered first Milan placement and compare its raw CPU medians."""
import argparse
from collections import Counter, defaultdict
from fractions import Fraction
import gzip
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import tarfile

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / "cloud-run-long-clock"
EVIDENCE = HERE / "evidence"
FREEZE = "adffba815bef91ce570ff7afc27806f728eec02e"
REGISTRATION = "6cde0c3d7e4a130dea34e0278d80331a3deb3e65f898d3fb3481d71f565a8de1"


def require(valid, message):
    if not valid:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def first_match(models, rule):
    batch, maximum = rule["batch_size"], rule["max_placements"]
    require(0 < len(models) <= maximum and len(models) % batch == 0, "incomplete placement batch")
    selected = next((i for i, model in enumerate(models) if model == rule["cpu_model"]), None)
    required = maximum if selected is None else (selected // batch + 1) * batch
    require(len(models) == required, "wrong batch stopping decision")
    return selected


def by_slot(rows):
    result = {r["slot"]:r for r in rows}
    require(len(result) == len(rows), "duplicate slot receipt")
    return result


def enrollment(rule, original):
    slots = read(EVIDENCE / "enrollment.json")
    deleted = by_slot(read(EVIDENCE / "cleanup.json"))
    audited = by_slot(read(EVIDENCE / "independent-deletion.json"))
    outcome = read(EVIDENCE / "outcome.json")
    index = first_match([r["cpu_model"] for r in slots], rule)
    require(set(deleted) == set(audited) == set(range(len(slots))) and outcome["slot"] == index
            and outcome["available"] is (index is not None) and outcome["placements"] == len(slots)
            and outcome["freeze"] == FREEZE and outcome["runs"] == (0 if index is None else len(rule["cloud_order"])),
            "enrollment or removal inventory mismatch")
    names, ids = set(), set()
    for i, row in enumerate(slots):
        removal, audit = deleted[i], audited[i]
        revision, = row["revisions"]
        gone, = removal["revisions"]
        name = row["service"]
        parts = revision["name"].split("/")
        settings = row["settings"]
        require(i == row["slot"] and row["freeze"] == FREEZE and row["absent_before"] is True
                and row["unauthenticated_status"] in (401,403) and row["cpu_model"], "unverified placement")
        require(settings["cpu"] in ("1000m","1") and settings["memory"] == "2Gi" and settings["image"] == original["image"]
                and settings["gen"] == "EXECUTION_ENVIRONMENT_GEN2" and not settings["boost"]
                and settings["max_instances"] == settings["concurrency"] == 1, "changed worker settings")
        require(name == removal["name"] == audit["service"] and name and name not in names
                and parts[-5:-1] == [rule["region"],"services",name,"revisions"]
                and row["uid"] == removal["uid"] == audit["service_uid"]
                and revision["name"] == gone["name"] == audit["revision"]
                and revision["uid"] == gone["uid"] == audit["revision_uid"], "wrong service or revision")
        pair = {row["uid"],revision["uid"]}
        require(len(pair) == 2 and all(pair) and ids.isdisjoint(pair)
                and removal["deleted_http"] == gone["deleted_http"] == audit["service_http"] == audit["revision_http"] == 404,
                "incomplete independent deletion")
        names.add(name)
        ids.update(pair)
    return slots, index, outcome


def observations(folder, original, targets, order, times, model):
    identity = read(folder / "identity.json")
    require(identity["cpu_model"] == model and identity["instance_uuid"]
            and identity["affinity"] == [min(identity["available_affinity"])]
            and identity["accounting"] == "linux_wait4_child_user_plus_system_us", "different CPU or clock")
    require(all(identity[k] == original[k] for k in ("runtime_sha256","runtime_versions","panel_sha256",
                                                     "guest_sha256","managed_guest_sha256","native_guest_sha256")),
            "changed guest, runtime or program panel")
    require(Counter(map(tuple, order)) == Counter((k,r) for k in targets for r in range(times)), "incomplete schedule")
    raw = gzip.decompress((folder / "trials.jsonl.gz").read_bytes())
    result = defaultdict(list)
    for ordinal, (line, (key, rep)) in enumerate(zip(raw.splitlines(), order, strict=True), 1):
        row = json.loads(line)
        t = targets[key]
        require((row["case"],row["rep"],row["ordinal"]) == (key,rep,ordinal)
                and all(row[k] == v for k,v in identity.items()), "changed row order or worker")
        require(all(row[k] == t[k] for k in ("input_sha256","program_sha256","stdout_sha256"))
                and row["executable_sha256"] == identity["runtime_sha256"][t["runtime"]]
                and row["returncode"] == 0, "changed submission, output or runtime")
        require(all(type(row[k]) is int and row[k] >= 0 for k in ("user_ns","system_ns","cpu_ns","elapsed_ns"))
                and row["elapsed_ns"] > 0 and row["cpu_ns"] == row["user_ns"] + row["system_ns"] > 0,
                "invalid native CPU time")
        result[key].append(row["cpu_ns"])
    return identity, result, sha256(raw).hexdigest()


def evaluate(archive=None):
    require(digest(HERE / "registration.json") == REGISTRATION, "changed prospective rule")
    rule = read(HERE / "registration.json")
    require(digest(SOURCE / "registration.json") == rule["original_registration_sha256"], "changed original registration")
    original = read(SOURCE / "registration.json")
    targets = {r["case"]:r for r in original["targets"]}
    gce = SOURCE / "evidence/gce"
    require(len(targets) == rule["target_count"] == 8 and original["payload_sha256"] == rule["payload_sha256"]
            and digest(gce / "trials.jsonl.gz") == rule["reference_journal_gzip_sha256"]
            and digest(gce / "identity.json") == rule["reference_identity_sha256"], "different panel or reference")
    if archive is not None:
        require(digest(archive) == rule["payload_sha256"], "changed payload archive")
        with tarfile.open(archive) as tar:
            for t in targets.values():
                for path, field in (("input","input_sha256"),("program","program_sha256"),("expected","stdout_sha256")):
                    require(sha256(tar.extractfile("targets/" + t[path]).read()).hexdigest() == t[field], "changed archive member")
    ref, truth, raw_hash = observations(gce, original, targets, original["orders"]["gce"], 7, rule["cpu_model"])
    audit = read(gce / "audit.json")
    platform = read(gce / "platform.json")
    require(ref["available_affinity"] == [1] and platform["threads_per_core"] == 1 and platform["cpu_platform"] == "AMD Milan"
            and platform["source"] == audit["freeze"] == rule["original_freeze"]
            and platform["registration_sha256"] == audit["registration_sha256"] == rule["original_registration_sha256"]
            and audit["trials_sha256"] == raw_hash and audit["identity_sha256"] == rule["reference_identity_sha256"]
            and audit["rows"] == 56 and audit["cases"] == 8
            and audit["median_ns"] == {k:median(vals) for k,vals in truth.items()}, "different pinned GCE reference")
    slots, index, decision = enrollment(rule, original)
    names = {"outcome.json","enrollment.json","cleanup.json","independent-deletion.json"}
    if index is not None:
        names.update({"identity.json","trials.jsonl.gz"})
    manifest = read(EVIDENCE / "manifest.json")
    require(set(manifest) == names and all(digest(EVIDENCE / n) == manifest[n] for n in names),
            "incomplete or changed Cloud Run evidence")
    result = dict(placements=len(slots), cpu_models=[r["cpu_model"] for r in slots], selected_slot=index,
                  available=index is not None, cloud_runs=decision["runs"], gce_runs=56, scale=rule["scale"], qualifies=False)
    if index is None:
        return result
    cloud, samples, _ = observations(EVIDENCE, original, targets, rule["cloud_order"], 3, rule["cpu_model"])
    selected = slots[index]
    require(cloud["instance_uuid"] == decision["uuid"] and cloud["instance_uuid"] != ref["instance_uuid"]
            and cloud["service"] == selected["service"] and cloud["revision"] == selected["revisions"][0]["name"].split("/")[-1],
            "worker changed since admission")
    result.update(compare(rule, targets, samples, truth))
    return result


def compare(rule, targets, samples, truth):
    factor = Fraction(*rule["scale"])
    tol = Fraction(*rule["target_fraction"])
    rows = {}
    for key, t in targets.items():
        raw, native = median(samples[key]), median(truth[key])
        estimate = factor * raw
        err = estimate / native - 1
        rows[key] = dict(runtime=t["runtime"], cloud_median_ns=raw, gce_median_ns=native, estimate_ns=estimate.as_integer_ratio(),
                         signed_error=float(err), passed=abs(err) <= tol)
    misses = sorted(k for k,r in rows.items() if not r["passed"])
    groups = {}
    for lang in sorted({t["runtime"] for t in targets.values()}):
        cells = [r for r in rows.values() if r["runtime"] == lang]
        groups[lang] = dict(passed=sum(r["passed"] for r in cells), total=len(cells))
    return dict(cases=rows, misses=misses, within_30=len(rows)-len(misses), by_runtime=groups, qualifies=not misses)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--archive", type=Path, help="also verify the previous study's exact payload bytes")
    cli.add_argument("--write", action="store_true")
    args = cli.parse_args()
    result = json.dumps(evaluate(args.archive), indent=2, sort_keys=True, allow_nan=False) + "\n"
    if args.write:
        (HERE / "results.json").write_text(result)
    elif result != (HERE / "results.json").read_text():
        raise SystemExit("different result from the registered native receipts")
    print("Verified the enrollment outcome, deletion receipts and pinned reference.")
