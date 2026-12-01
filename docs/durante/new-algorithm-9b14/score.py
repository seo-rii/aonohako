"""Validate the registered Cloud Run placement against the existing pinned GCE journal."""
import argparse
from fractions import Fraction
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / "new-algorithm-milan"
EVIDENCE = HERE / "evidence"
FREEZE = "ad41b0a60fd30c0eac6ca596e5b0131ed9fa483e"
REGISTRATION = "e213531635bf769cc2d0f2677098f139e58210ae304fce50146ae0cb85e8362a"
spec = importlib.util.spec_from_file_location("original_panel_score", SOURCE / "score.py")
panel = importlib.util.module_from_spec(spec)
spec.loader.exec_module(panel)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def first_eligible(models, rule):
    batch = rule["batch_size"]
    cap = rule["max_placements"]
    if not 0 < len(models) <= cap or len(models) % batch:
        raise ValueError("incomplete placement batch")
    slot = next((n for n, model in enumerate(models) if model == rule["cpu_model"]), None)
    needed = cap if slot is None else (slot // batch + 1) * batch
    if len(models) != needed:
        raise ValueError("enrollment stopped in the wrong batch")
    return slot


def enrollment(rule, original):
    slots = panel.read(EVIDENCE / "enrollment.json")
    deletion = panel.read(EVIDENCE / "cleanup.json")
    independent = panel.read(EVIDENCE / "independent-deletion.json")
    outcome = panel.read(EVIDENCE / "outcome.json")
    slot = first_eligible([r["cpu_model"] for r in slots], rule)
    available = slot is not None
    panel.require(outcome["freeze"] == FREEZE and outcome["available"] is available and outcome["slot"] == slot
                  and outcome["placements"] == len(slots)
                  and outcome["runs"] == (rule["target_count"] * rule["cloud_repetitions"] if available else 0),
                  "changed admission decision")
    uids = set()
    names = set()
    for index, (item, deleted, audit) in enumerate(zip(slots, deletion, independent, strict=True)):
        service = item["service"]
        revision, = item["revisions"]
        gone, = deleted["revisions"]
        path = revision["name"].split("/")
        settings = item["settings"]
        panel.require(item["freeze"] == FREEZE and item["absent_before"] is True
                      and index == item["slot"] == deleted["slot"] == audit["slot"]
                      and item["unauthenticated_status"] in (401, 403), "ineligible private service")
        panel.require(settings["image"] == original["image"] and settings["gen"] == "EXECUTION_ENVIRONMENT_GEN2"
                      and settings["cpu"] in ("1000m", "1") and settings["memory"] == "2Gi"
                      and settings["concurrency"] == settings["max_instances"] == 1 and not settings["boost"],
                      "wrong Cloud Run placement settings")
        panel.require(service == audit["service"] == deleted["name"] and service not in names and bool(service)
                      and len(path) >= 6 and path[-5:] == [rule["region"], "services", service, "revisions", path[-1]]
                      and item["uid"] == audit["service_uid"] == deleted["uid"]
                      and revision["name"] == audit["revision"] == gone["name"]
                      and revision["uid"] == audit["revision_uid"] == gone["uid"], "wrong deletion identity")
        ids = {item["uid"],revision["uid"]}
        panel.require(len(ids) == 2 and all(ids) and ids.isdisjoint(uids)
                      and gone["deleted_http"] == deleted["deleted_http"] == audit["revision_http"]
                      == audit["service_http"] == 404, "incomplete or duplicate deletion evidence")
        names.add(service)
        uids.update(ids)
    return slots, slot, outcome


def summarize(rows):
    keys = sorted(rows)
    errors = [rows[k]["relative_error"] for k in keys]
    return dict(total=len(keys), within_30=sum(rows[k]["within_30"] for k in keys),
                lowest=min(keys,key=lambda k:rows[k]["relative_error"]),
                highest=max(keys,key=lambda k:rows[k]["relative_error"]),
                median_absolute_error=median(abs(e) for e in errors))


def evaluate():
    panel.require(digest(HERE / "registration.json") == REGISTRATION, "changed prospective registration")
    rule = panel.read(HERE / "registration.json")
    panel.require(digest(SOURCE / "registration.json") == rule["original_registration_sha256"]
                  and digest(SOURCE / "panel.tar.gz") == rule["panel_archive_sha256"]
                  and digest(SOURCE / "evidence/gce/trials.jsonl.gz") == rule["gce_journal_gzip_sha256"],
                  "different payload or archived reference")
    original = panel.read(SOURCE / "registration.json")
    slots, index, outcome = enrollment(rule, original)
    files = {"enrollment.json", "cleanup.json", "independent-deletion.json", "outcome.json"}
    if index is not None:
        files.update({"identity.json", "trials.jsonl.gz"})
    manifest = panel.read(EVIDENCE / "manifest.json")
    panel.require(set(manifest) == files and all(digest(EVIDENCE / name) == manifest[name] for name in files),
                  "incomplete or altered evidence")
    outputs = panel.checked_cases(original)
    reference, gce = panel.observe(SOURCE / "evidence/gce", original, outputs, rule["gce_repetitions"])
    panel.verify_gce(original, reference)
    report = dict(placements=len(slots), selected_slot=index, scale=rule["scale"], available=index is not None,
                  qualifies=False, cloud_runs=outcome["runs"], gce_runs=sum(map(len,gce.values())))
    if index is None:
        return report
    identity, cloud = panel.observe(EVIDENCE, dict(original, cpu_model=rule["cpu_model"]), outputs,
                                   rule["cloud_repetitions"])
    selected = slots[index]
    panel.require(identity["service"] == selected["service"] and identity["revision"] == selected["revisions"][0]["name"].split("/")[-1]
                  and identity["instance_uuid"] == outcome["uuid"] and identity["instance_uuid"] != reference["instance_uuid"],
                  "worker changed between admission and measurement")
    factor = Fraction(*rule["scale"])
    tolerance = Fraction(*rule["target_fraction"])
    rows = {}
    for case in original["cases"]:
        key = case["case"]
        observed = median(cloud[key])
        native = median(gce[key])
        estimate = factor * observed
        error = estimate / native - 1
        rows[key] = dict(runtime=case["language"], cloud_ns=observed, gce_ns=native, estimate_ns=estimate.as_integer_ratio(),
                         relative_error=float(error), within_30=abs(error) <= tolerance)
    panel.require(len(rows) == rule["target_count"], "missing scored target")
    report.update(cases=rows, overall=summarize(rows), misses=sorted(k for k in rows if not rows[k]["within_30"]),
                  qualifies=all(r["within_30"] for r in rows.values()),
                  by_runtime={lang:summarize({k:r for k,r in rows.items() if r["runtime"] == lang})
                              for lang in original["runtime_sha256"]})
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--write", action="store_true")
    args = cli.parse_args()
    text = json.dumps(evaluate(), indent=2, sort_keys=True, allow_nan=False) + "\n"
    if args.write:
        (HERE / "results.json").write_text(text)
    elif text != (HERE / "results.json").read_text():
        raise SystemExit("stored results differ from the registered native journals")
    print("Verified placement, deletion, GCE reference and the registered outcome.")
