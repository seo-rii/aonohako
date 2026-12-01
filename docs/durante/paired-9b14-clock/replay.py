"""Verify the frozen enrollment boundary and every service and revision deletion."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
FREEZE = '594ecce2ef947176d03c8d7389dceecc760fec8f'
REGISTRATION = 'e4200031059a595f3bdc8b659f950feec88db0d6a6a3c1e87fad75e19eb678bf'


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_bytes())


def verify_slots(registration, slots, cleanup, audited):
    require(len(slots) in (3, 6, 9, 12) and len(cleanup) == len(audited) == len(slots), "incomplete enrollment or cleanup")
    chosen = []
    resources = set()
    by_slot = {r["slot"]: r for r in cleanup}
    gone = {r["service"]: r for r in audited}
    for i, row in enumerate(slots):
        r = by_slot[i]
        rev, = row["revisions"]
        deleted, = r["revisions"]
        uid = row["uid"]
        ids = {row["service"], uid, rev["name"], rev["uid"]}
        require(len(ids) == 4 and not ids & resources and row["slot"] == i and row["absent_before"] and
                row["service"].startswith("aono-pair9-") and row["stage"] == "commission" and row["unauthenticated_status"] in (401,403),
                "unverified distinct private deployment")
        resources.update(ids)
        cfg = row["settings"]
        require(cfg["cpu"] in ("1","1000m") and cfg["memory"] == "2Gi" and cfg["concurrency"] == cfg["max_instances"] == 1
                and cfg["gen"] == "EXECUTION_ENVIRONMENT_GEN2" and not cfg["boost"], "worker settings differ")
        require(r["name"] == row["service"] and r["uid"] == uid and r["deleted_http"] == 404
                and deleted == dict(rev, deleted_http=404) and gone[row["service"]] == dict(service=row["service"], revision=rev["name"], service_http=404, revision_http=404), "missing independent deletion")
        if row["cpu_model"] == registration["model"]:
            chosen.append(i)
    if len(chosen) < 2:
        require(len(slots) == 12, "enrollment ended before the second match or cap")
        return []
    require(len(slots) == (chosen[1] // 3 + 1) * 3, "enrollment continued after first eligible batch")
    return chosen[:2]


def replay(folder):
    reg = read(HERE / "registration.json")
    require(sha256((HERE / "registration.json").read_bytes()).hexdigest() == REGISTRATION, "changed preregistration")
    protocol = read(folder / "protocol.json")
    require(protocol["registration_sha256"] == REGISTRATION and protocol["freeze"] == FREEZE
            and protocol["image"] == reg["image"] and protocol["bootstrap"] == reg["bootstrap_sha256"]
            and {k: f["sha256"] for k, f in protocol["files"].items()} ==
            dict(server=reg["server_sha256"], panel=reg["native_panel_sha256"], runtime=reg["runtime_bundle_sha256"],
                 managed=reg["managed_panel_archive_sha256"]), "different commissioning configuration")
    slots = read(folder / "enrollment.json")
    selected = verify_slots(reg, slots, read(folder / "cleanup.json"), read(folder / "independent.json"))
    require(not selected, "a qualifying pair requires complete managed and native receipts")
    require(read(folder / "outcome.json") == dict(available=False, slots=[], completed=0)
            and all("install" not in row and "instance" not in row for row in slots), "unexpected measurements")
    models = Counter(row["cpu_model"] for row in slots)
    return dict(available=False, placement_limit=reg["maximum"], placements=len(slots),
                candidate_slots=[row["slot"] for row in slots if row["cpu_model"] == reg["model"]],
                models=dict(models), native_submissions=0, managed_submissions=0,
                numeric_accuracy=None, cutoff_agreement=None, deleted_services=len(slots), deleted_revisions=len(slots))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    result = json.dumps(replay(HERE / "evidence"), sort_keys=True, indent=2) + "\n"
    expected = HERE / "results.json"
    if args.write:
        expected.write_text(result)
    elif result != expected.read_text():
        raise SystemExit("published paired-worker enrollment differs from the evidence")
    print("Verified the 12-slot cap, absence of the required pair, and both sets of deletion checks.")
