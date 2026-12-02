"""Replay the two prespecified estimates from recorded placement and CPU journals."""
import argparse
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import sys

HERE = Path(__file__).resolve().parent
STUDIES = HERE.parent
PROBES = STUDIES / "cloud-run-global-probes"
PANEL = STUDIES / "cloud-run-probe-fleets"
sys.path.insert(0, str(PROBES))
from evaluate import check_cloud
from clock_model import calibrate
from score import journal, series


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def reference(study, expected_registration, frozen_commit):
    registration = study / "registration.json"
    if digest(registration) != expected_registration:
        raise ValueError("reference registration changed")
    reg = json.loads(registration.read_bytes())
    identity, times, _ = check_cloud(study / "evidence/gce", "gce", reg,
                                     frozen_commit, expected_registration, study / "guest.py")
    return reg, identity, times


def replay(evidence):
    fixed, _, probe_times = reference(PROBES,
        "decc9f06ba580586af162f509b36ed9f9f76454a051901253f6915beffe97324",
        "3a5d88fd55f080cbc5ba3776c86bb408a4cecd49")
    reg, ref_identity, truth = reference(PANEL,
        "ea69620e55454fde11f5d80419d898d0fb3150046e10036330b4d0ed6e3fca9e",
        "67d265f89f4eb8cb4e9db8bfdf5ac7b8f2834b60")
    controls = reg["control_keys"]
    if controls != fixed["control_keys"] or len(reg["holdout_keys"]) != 48:
        raise ValueError("different control or target panel")
    seen = set()
    workers, control_runs, placements = [], [], []
    for slot in range(5):
        phase = f"h{slot}"
        path = evidence / phase
        ident, medians, journal_sha = series(path, phase, reg)
        cloud = json.loads((path / "cloud.json").read_bytes())
        revision, = cloud["revisions"]
        keys = [ident["instance_uuid"], ident["service"], ident["revision"], cloud["uid"], revision["uid"]]
        if (not all(keys) or len(set(keys)) != len(keys) or seen.intersection(keys)
                or cloud["slot"] != slot or cloud["service"] != ident["service"]
                or revision["name"].split("/")[-1] != ident["revision"]
                or ident["affinity"] != [min(ident["available_affinity"])]
                or cloud["freeze"] != FREEZE or cloud["image"] != reg["image"]
                or cloud["panel_sha256"] != reg["payload_sha256"]
                or cloud["runtime_bundle_sha256"] != reg["runtime_bundle_sha256"]
                or cloud["unauthenticated_status"] not in (401, 403)
                or not cloud["absent_before"] or cloud["deleted_http"] != 404 or revision["deleted_http"] != 404
                or cloud["rows"] != 216 or cloud["identity_sha256"] != digest(path / "identity.json")
                or cloud["journal_sha256"] != journal_sha):
            raise ValueError(f"inconsistent deployment or raw data for slot {slot}")
        seen.update(keys)
        expected = dict(cpu=cloud["settings"]["cpu"], memory="2Gi", cpu_idle=True,
                        concurrency=1, gen2=True, max_instances=1, startup_cpu_boost=False)
        if expected["cpu"] not in ("1", "1000m") or cloud["settings"] != expected:
            raise ValueError(f"different worker settings at {phase}")
        for key in ("guest_sha256", "managed_guest_sha256", "native_guest_sha256", "probe_guest_sha256",
                    "panel_sha256", "accounting", "runtime_sha256", "runtime_versions"):
            if ident[key] != ref_identity[key]:
                raise ValueError(f"{phase} differs from the pinned reference in {key}")
        by_control = {name: [] for name in controls}
        for line in journal(path).splitlines():
            r = json.loads(line)
            if type(r["elapsed_ns"]) is not int or r["elapsed_ns"] <= 0:
                raise ValueError(f"invalid wall time in {phase}")
            if r["case"] in by_control:
                by_control[r["case"]].append(r["cpu_ns"])
        control_runs.append([by_control[name] for name in controls])
        workers.append(medians)
        placements.append(ident["cpu_model"])
    profiles = calibrate([probe_times[k] for k in controls], control_runs, selection="enrolled")
    rows = {}
    for case in reg["holdout_keys"]:
        native = median(truth[case])
        ordered = sorted(p.scale * workers[p.slot][case] for p in profiles)
        estimates = {}
        for name, value in (("second", ordered[1]), ("third", ordered[2])):
            error = value / native - 1
            estimates[name] = dict(cpu_ns=value.as_integer_ratio(), error=float(error),
                                   within_30=abs(error) <= Fraction(3, 10))
        rows[case] = dict(native_ns=native, **estimates)
    summary = {}
    for name in ("second", "third"):
        errors = {case: row[name]["error"] for case, row in rows.items()}
        worst = max(errors, key=lambda case: abs(errors[case]))
        summary[name] = dict(total=len(rows), within_30=sum(row[name]["within_30"] for row in rows.values()),
                             worst_case=worst, worst_signed_error=errors[worst],
                             median_absolute_error=median(map(abs, errors.values())))
    return dict(rows=rows, summary=summary, placements=placements,
                scales=[p.scale.as_integer_ratio() for p in profiles])


FREEZE = "47235cc1decaac38a0cb2cea95a618b9766a69ab"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    result = replay(HERE / "evidence")
    raw = json.dumps(result, sort_keys=True, indent=2) + "\n"
    saved = HERE / "results.json"
    if args.write:
        saved.write_text(raw)
    elif saved.read_text() != raw:
        raise SystemExit("stored results differ")
    print(json.dumps(result["summary"], indent=2))
