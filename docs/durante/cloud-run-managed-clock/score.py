"""Verify completed runs and compare the shared clock with the pinned CPU."""
import argparse
from collections import Counter, defaultdict
import gzip
from fractions import Fraction
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
FREEZE = "a4f335428f73428a320ba4e594fd3be1c3a8ad79"
REGISTRATION_SHA256 = "260e61291a4d0e2edcb6422e4865011a8b0cc44a19d452b6208f54b5eb215a7f"
COMMON = HERE.parent / "cloud-run-common-clock"


def read_json(path):
    return json.loads(path.read_bytes())


def journal(directory):
    raw = directory / "trials.jsonl"
    if raw.exists():
        return raw.read_bytes()
    return gzip.decompress(raw.with_suffix(".jsonl.gz").read_bytes())


def validate_registration(reg):
    from corpus import SCALES, SIZES
    from prepare import LABELS, TARGETS

    cases = reg["cases"]
    expected_grid = Counter(product(TARGETS, SIZES, SCALES))
    if Counter((r["language"], r["problem"], r["scale"]) for r in cases) != expected_grid:
        raise ValueError("incomplete registered runtime, algorithm or scale")
    case_ids = {r["case"] for r in cases}
    if len(case_ids) != len(cases):
        raise ValueError("duplicate case identifier")
    fixtures = defaultdict(set)
    for r in cases:
        fixtures[r["problem"], r["scale"]].add((r["input_sha256"], r["stdout_sha256"]))
    if any(len(digests) != 1 for digests in fixtures.values()):
        raise ValueError("different fixture or answer across runtimes")
    phases = {f"h{i}" for i in range(12)} | {"gce"}
    if (set(reg["orders"]) != phases or reg["required_cpu_models"] != LABELS
            or reg["batch_size"] != 3 or reg["max_placements"] != 12):
        raise ValueError("changed enrollment or CPU cohorts")
    for phase, schedule in reg["orders"].items():
        runs = 7 if phase == "gce" else 3
        if Counter(map(tuple, schedule)) != Counter(product(case_ids, range(runs))):
            raise ValueError(f"incomplete registered schedule for {phase}")


def series(directory, phase, registration):
    identity = read_json(directory / "identity.json")
    rows = journal(directory)
    expected = registration["orders"][phase]
    lines = rows.splitlines()
    if len(lines) != len(expected) or identity["panel_sha256"] != registration["panel_sha256"]:
        raise ValueError(f"incomplete or different panel at {phase}")
    cases = {c["case"]: c for c in registration["cases"]}
    samples = defaultdict(list)
    for ordinal, (line, (case, rep)) in enumerate(zip(lines, expected), 1):
        row = json.loads(line)
        target = cases[case]
        if (row["case"], row["rep"], row["ordinal"]) != (case, rep, ordinal):
            raise ValueError(f"unexpected execution order at {phase}/{ordinal}")
        if (any(row[k] != v for k, v in identity.items())
                or any(row[k] != target[k] for k in ("program_sha256", "input_sha256", "stdout_sha256"))
                or row["executable_sha256"] != identity["runtime_sha256"][target["language"]]):
            raise ValueError(f"different workload or runtime at {phase}/{ordinal}")
        if (row["accounting"] != "linux_wait4_child_user_plus_system_us" or row["returncode"] != 0
                or any(type(row[k]) is not int or row[k] < 0 for k in ("user_ns", "system_ns", "cpu_ns"))
                or row["cpu_ns"] != row["user_ns"] + row["system_ns"] or row["cpu_ns"] == 0):
            raise ValueError(f"invalid CPU receipt at {phase}/{ordinal}")
        samples[case].append(row["cpu_ns"])
    return identity, {case: median(times) for case, times in samples.items()}, sha256(rows).hexdigest()


def common_scale_floor(rows):
    """Minimum worst relative error possible with a single positive multiplier."""
    def ratio(row):
        return Fraction(row["cpu_ns"]) / Fraction(row["reference_ns"])
    low = min(rows, key=ratio)
    high = max(rows, key=ratio)
    a, b = ratio(low), ratio(high)
    # Equalize the underprediction at a and the overprediction at b.
    return dict(minimum_worst_error=float((b - a) / (a + b)),
                lower_ratio=dict(case=low["case"], fleet=low["fleet"], ratio=float(a)),
                upper_ratio=dict(case=high["case"], fleet=high["fleet"], ratio=float(b)))


def compare(references, estimates, languages):
    records = []
    for fleet, times in estimates:
        for case, time in times.items():
            target = references[case]
            records.append(dict(case=case, language=languages[case], fleet=list(fleet), cpu_ns=time,
                                reference_ns=target, relative_error=(time - target) / target))
    def summarize(rows):
        if not rows:
            return dict(total=0, within_30=0)
        worst = max(rows, key=lambda row: abs(row["relative_error"]))
        return dict(total=len(rows), within_30=sum(10 * abs(r["cpu_ns"] - r["reference_ns"]) <= 3 * r["reference_ns"] for r in rows),
                    median_abs_error=median(abs(row["relative_error"]) for row in rows), worst=worst,
                    common_scale_floor=common_scale_floor(rows))
    return dict(overall=summarize(records),
                by_language={lang: summarize([r for r in records if r["language"] == lang]) for lang in sorted(set(languages.values()))},
                comparisons=records)


def check_deployment(cloud, registration, identity, phase, digest):
    expected = dict(frozen_commit=FREEZE, project="hancomac", registration_sha256=REGISTRATION_SHA256,
                    archive_sha256=registration["payload_sha256"], runtime_bundle_sha256=registration["runtime_bundle_sha256"],
                    image=registration["image"], service=identity["service"], journal_sha256=digest,
                    rows=len(registration["orders"][phase]))
    if phase == "gce":
        expected.update(zone="asia-northeast3-a", machine_type="n2d-standard-4", cpu_platform="AMD Milan",
                        threads_per_core=1, instance_http=404, boot_disk_http=404, external_ip=False,
                        service_account=False, disk_auto_delete=True, key_removed=True,
                        boot_image="debian-12-bookworm-v20261117", boot_image_id="2250282185721494505")
        if identity["affinity"] != [1] or not cloud.get("instance_id") or not cloud.get("disk_id"):
            raise ValueError("unverified pinned reference identity or affinity")
    else:
        expected.update(phase=phase, region=registration["region"], deleted_http=404, public_invoker=False,
                        revision=identity["revision"], bootstrap_sha256=sha256((COMMON / "bootstrap.py").read_bytes()).hexdigest(),
                        runtime_bootstrap_sha256=sha256((HERE / "runtime_bootstrap.py").read_bytes()).hexdigest())
        settings = cloud["settings"]
        if (settings["concurrency"] != 1 or settings["max_instances"] != 1 or settings["cpu"] not in ("1", "1000m")
                or settings["gen2"] is not True or settings["startup_cpu_boost"] is not False
                or cloud["unauthenticated_status"] not in (401, 403)):
            raise ValueError(f"different worker configuration at {phase}")
    if any(cloud.get(key) != value for key, value in expected.items()):
        raise ValueError(f"inconsistent deployment or cleanup at {phase}")


def score(root):
    if sha256((HERE / "registration.json").read_bytes()).hexdigest() != REGISTRATION_SHA256:
        raise ValueError("changed registration")
    reg = read_json(HERE / "registration.json")
    validate_registration(reg)
    ref_id, reference, reference_sha = series(root / "gce", "gce", reg)
    check_deployment(read_json(root / "gce/cloud.json"), reg, ref_id, "gce", reference_sha)
    if (ref_id["guest_sha256"] != sha256((HERE / "guest.py").read_bytes()).hexdigest()
            or ref_id["native_guest_sha256"] != sha256((COMMON / "guest.py").read_bytes()).hexdigest()):
        raise ValueError("unexpected benchmark guest")
    hosts = {}
    inventory = {}
    uuids = {ref_id["instance_uuid"]}
    cohorts = {model: [] for model in reg["required_cpu_models"]}
    for n in range(reg["max_placements"]):
        phase = f"h{n}"
        directory = root / phase
        if not directory.exists():
            break
        if n and n % reg["batch_size"] == 0 and all(cohorts.values()):
            raise ValueError("placement after the registered stopping boundary")
        ident, medians, digest = series(directory, phase, reg)
        cloud = read_json(directory / "cloud.json")
        check_deployment(cloud, reg, ident, phase, digest)
        for key in ("service_uid", "revision_uid"):
            uid = cloud[key]
            if not uid or uid in uuids:
                raise ValueError(f"reused infrastructure at {phase}")
            uuids.add(uid)
        if sha256((directory / "identity.json").read_bytes()).hexdigest() != cloud["identity_sha256"]:
            raise ValueError(f"changed worker identity at {phase}")
        if (ident["instance_uuid"] in uuids or any(ident[k] != ref_id[k] for k in
                ("guest_sha256", "native_guest_sha256", "runtime_sha256", "runtime_versions", "panel_sha256"))):
            raise ValueError(f"different runtime or duplicate instance at {phase}")
        uuids.add(ident["instance_uuid"])
        hosts[phase] = medians
        inventory[phase] = ident["cpu_model"]
        if ident["cpu_model"] in cohorts:
            cohorts[ident["cpu_model"]].append(phase)
    if len(hosts) % reg["batch_size"] or (not all(cohorts.values()) and len(hosts) != reg["max_placements"]):
        raise ValueError("incomplete enrollment")
    if set(p.name for p in root.glob("h[0-9]*")) != set(hosts):
        raise ValueError("noncontiguous Cloud Run hosts")
    languages = {r["case"]: r["language"] for r in reg["cases"]}
    fleets = [(f, {c: median(hosts[h][c] for h in f) for c in reference}) for f in product(*cohorts.values())]
    balanced = compare(reference, fleets, languages)
    single = compare(reference, [((h,), m) for h, m in hosts.items()], languages)
    summary = balanced["overall"]
    return dict(primary_passed=bool(fleets) and summary["within_30"] == summary["total"], reference_cpu=ref_id["cpu_model"],
                reference_affinity=ref_id["affinity"], reference_median_ns=reference, placements=inventory,
                balanced=balanced, single=single)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--evidence", type=Path, default=HERE / "evidence")
    cli.add_argument("--write", action="store_true")
    args = cli.parse_args()
    result = json.dumps(score(args.evidence), ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    path = HERE / "results.json"
    if args.write:
        path.write_text(result)
    elif result != path.read_text():
        raise SystemExit("results differ from recorded report")
    print("Verified managed-runtime CPU receipts and score.")
