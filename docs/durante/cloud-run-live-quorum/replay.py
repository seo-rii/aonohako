"""Verify the five live worker journals and compare cutoff decisions with separate ample runs."""
import argparse
from collections import Counter, defaultdict, deque
from datetime import datetime
from fractions import Fraction
import gzip
import json
from pathlib import Path
from statistics import median
import sys

from coordinator import (AC, HERE, NATIVE, NATIVE_GUEST, PROBES, TLE, WA, digest, originals, require,
                         run_fleet, setup, validate_receipt)
from clock_model import estimate
from threshold_vote import BoundResult, RunRequest, _receipt_vote

COMMON = HERE.parent / "cloud-run-common-clock"
MANAGED = HERE.parent / "cloud-run-managed-clock"
sys.path.append(str(COMMON))
from register import order_for

FREEZE = "f7272385ad4d529e76b8c244f31c623442265cfc"
REGISTRATION = "3f0c4c51609cee0e24afb48887833b563818e82e23fb575bf311d97f181d8841"


def read(path):
    return json.loads(path.read_bytes())


def file_hash(path):
    return digest(path.read_bytes())


def schedule(stage, slot, keys):
    return [pair for pair in order_for(f"live-quorum-v1/{stage}/h{slot}", keys) if pair[1] < 3]


def journal(folder, cloud, filename, kind):
    raw = gzip.decompress((folder / f"{filename}.jsonl.gz").read_bytes())
    require(digest(raw) == cloud[kind + "_journal_sha256"], f"{folder.name} {kind} journal digest")
    rows = list(map(json.loads, raw.splitlines()))
    require(len(rows) == cloud[kind + "_rows"], f"{folder.name} {kind} journal count")
    return rows


def verify_worker(folder, reg, slot, source, all_ids):
    cloud = read(folder / "cloud.json")
    identity = read(folder / "identity.json")
    expected = dict(slot=slot, phase=f"h{slot}", service=identity["service"], revision=identity["revision"],
                    frozen_commit=FREEZE, project="hancomac", region="asia-northeast3", image=reg["image"],
                    archive_sha256=reg["payload_sha256"], registration_sha256=REGISTRATION,
                    runtime_bundle_sha256=reg["runtime_bundle_sha256"], bootstrap_sha256=file_hash(COMMON / "bootstrap.py"),
                    runtime_bootstrap_sha256=file_hash(MANAGED / "runtime_bootstrap.py"), public_invoker=False,
                    deleted_http=404, identity_sha256=file_hash(folder / "identity.json"), probe_rows=72, ample_rows=21)
    settings = cloud["settings"]
    require(all(cloud.get(k) == v for k, v in expected.items()) and cloud["unauthenticated_status"] in (401, 403)
            and settings.get("cpu") in ("1", "1000m") and settings.get("gen2") is True
            and settings.get("startup_cpu_boost") is False and settings.get("concurrency") == settings.get("max_instances") == 1
            and datetime.fromisoformat(cloud["finished"]) > datetime.fromisoformat(cloud["started"])
            and cloud["rows"] == 93 + cloud["decision_rows"], f"unmatched service setup or deletion at {slot}")
    identifiers = [identity[k] for k in ("service", "revision", "instance_uuid")] + [cloud["service_uid"], cloud["revision_uid"]]
    require(all(identifiers) and len(set(identifiers)) == 5 and not all_ids.intersection(identifiers), "reused enrollment")
    all_ids.update(identifiers)

    probe = identity["probe_identity"]
    require(identity["affinity"] == [min(identity["available_affinity"])] and identity["worker_endpoint"] == "/execute"
            and identity["backend"] == "helper" and identity["transport"] == "embedded" and identity["worker_pid"] > 0
            and identity["short_case_sampling"] is False and identity["cpu_normalization"] is False
            and all(identity[k] == reg[k] for k in ("probe_payload_sha256", "live_payload_sha256", "live_panel_sha256",
                                                      "probe_panel_sha256", "worker_sha256", "panel_sha256", "guest_sha256"))
            and identity["guest_sha256"] == file_hash(HERE / "guest.py") and identity["live_guest_sha256"] == NATIVE_GUEST
            and identity["probe_guest_sha256"] == probe["guest_sha256"] == file_hash(PROBES / "guest.py")
            and probe["panel_sha256"] == reg["probe_panel_sha256"]
            and all(identity[k] == v for k, v in probe.items() if k not in ("guest_sha256", "panel_sha256"))
            and all(identity[k] == source[k] for k in ("runtime_sha256", "runtime_versions", "accounting",
                                                       "native_guest_sha256", "managed_guest_sha256")),
            f"worker, affinity or runtime bytes changed at {slot}")
    return cloud, identity


def load_samples(folder, cloud, identity, slot, control_keys, control_cases):
    probes = {k: [None] * 3 for k in control_keys}
    for ordinal, (row, (key, rep)) in enumerate(zip(journal(folder, cloud, "probes", "probe"),
                                                   schedule("probes", slot, control_keys), strict=True), 1):
        c = control_cases[key]
        require((row["ordinal"], row["case"], row["rep"]) == (ordinal, key, rep)
                and all(row[k] == v for k, v in identity.items()) and row["returncode"] == 0
                and row["elapsed_ns"] > 0 and row["cpu_ns"] == row["user_ns"] + row["system_ns"] > 0
                and all(type(row[k]) is int and row[k] >= 0 for k in ("cpu_ns", "user_ns", "system_ns"))
                and row["executable_sha256"] == identity["runtime_sha256"][c["language"]]
                and all(row[k] == c[k] for k in ("program_sha256", "input_sha256", "stdout_sha256")),
                f"invalid fixed probe at {slot}/{ordinal}")
        probes[key][rep] = row["cpu_ns"]
    ample = {k: [None] * 3 for k in originals()}
    for ordinal, (row, (name, rep)) in enumerate(zip(journal(folder, cloud, "ample", "ample"),
                                                     schedule("ample", slot, list(ample)), strict=True), 1):
        case = originals()[name]
        req = RunRequest(slot, rep, 2000)
        result = validate_receipt(identity, case, req, row)
        valid_native = _receipt_vote(req, BoundResult(req, result), Fraction(1), 2_000_000_000)
        require(valid_native and row["ordinal"] == ordinal and row["stdout"] == case["solver_stdout"]
                and result["status"] == (AC if case["correct"] else WA), "invalid independent ample control")
        ample[name][rep] = row["cpu_ns"]
    return probes, ample


def replay(root):
    require(file_hash(HERE / "registration.json") == REGISTRATION, "live registration changed")
    reg = read(HERE / "registration.json")
    source = read(PROBES / "evidence/gce/identity.json")
    registered = read(PROBES / "registration.json")
    old_live = read(NATIVE / "registration.json")
    require(reg["probe_payload_sha256"] == registered["payload_sha256"]
            and reg["live_payload_sha256"] == old_live["payload_sha256"]
            and reg["runtime_bundle_sha256"] == registered["runtime_bundle_sha256"], "parent archive mismatch")
    require({p.name for p in root.glob("h*") if p.is_dir()} == {f"h{i}" for i in range(5)}, "incomplete fleet")
    control_cases = {r["case"]: r for r in registered["cases"]}
    ids = set()
    identities, groups, ample_samples, records, placements = [], [], [], [], []
    for slot in range(5):
        folder = root / f"h{slot}"
        cloud, identity = verify_worker(folder, reg, slot, source, ids)
        probe, ample = load_samples(folder, cloud, identity, slot, reg["controls"], control_cases)
        rows = journal(folder, cloud, "decisions", "decision")
        for ordinal, wrapper in enumerate(rows, 22):
            require(wrapper["response"]["ordinal"] == ordinal and wrapper["slot"] == slot and wrapper["role"] == "threshold"
                    and type(wrapper["round_trip_ns"]) is int and wrapper["round_trip_ns"] > 0,
                    "out-of-order or unmeasured public dispatch")
        placements.append(dict(slot=slot, service=identity["service"], revision=identity["revision"],
                               cpu_model=identity["cpu_model"], deleted_http=cloud["deleted_http"],
                               identity_sha256=cloud["identity_sha256"], decision_rows=len(rows)))
        identities.append(identity)
        groups.append(probe)
        ample_samples.append(ample)
        records.append(deque(rows))

    profile = setup(reg, groups)
    sums = defaultdict(Counter)
    gold_differences = []

    def launch(name, limit_ms, req):
        # AssertionError is deliberately distinct from a native or transport
        # failure returned by the live coordinator. Corrupt replay evidence
        # must stop verification, even when the original outcome is unavailable.
        pending = records[req.slot]
        if not pending:
            raise AssertionError("missing expected native call")
        wrapper = pending.popleft()
        if (wrapper["case"], wrapper["limit_ms"], wrapper["rep"], wrapper["raw_limit_ms"]) != (
                name, limit_ms, req.repetition, req.raw_limit_ms):
            raise AssertionError("public request differs from adaptive schedule")
        row = wrapper["response"]
        result = row["result"]
        if result["status"] in (AC, WA) and row["stdout"] != originals()[name]["solver_stdout"]:
            gold_differences.append(dict(case=name, limit_ms=limit_ms, slot=req.slot, rep=req.repetition))
        stats = sums[name, limit_ms]
        stats["round_trip_ns"] += wrapper["round_trip_ns"]
        stats["handler_elapsed_ns"] += row["elapsed_ns"]
        if type(result.get("wall_time_ms")) is int:
            stats["native_wall_ms"] += result["wall_time_ms"]
        if type(result.get("cpu_time_ns")) is int:
            stats["reported_cpu_ns"] += result["cpu_time_ns"]
        return row

    actual = run_fleet(reg, groups, launch, identities=identities)
    require(not any(records) and actual == read(root / "verdicts.json"), "extra rows or published live verdicts differ")
    prices = {key: estimate(profile, {s: samples[key] for s, samples in enumerate(ample_samples)}, selection="enrolled")
              for key in originals()}
    ranges = {key: [median(w.scale * extremum(ample_samples[w.slot][key]) for w in profile)
                    for extremum in (min, max)] for key in originals()}
    rows = []
    for decision in actual:
        key, limit, result = decision["case"], decision["limit_ms"], decision["result"]
        value = prices[key]
        expect = value <= limit * 1_000_000
        expected_status = (AC if originals()[key]["correct"] else WA) if expect else TLE
        metrics = sums[key, limit]
        low, high = ranges[key]
        rows.append(dict(case=key, limit_ms=limit, ample_estimate_ns=value.as_integer_ratio(),
                         ample_observed_range_ns=[v.as_integer_ratio() for v in (low, high)],
                         limit_in_observed_range=low <= limit * 1_000_000 <= high, expected_within_limit=expect,
                         within_limit=result["within_limit"], expected_status=expected_status, status=result["status"],
                         reason=result.get("reason"), native_statuses=result["native_statuses"], launches=result["launches"],
                         **metrics))
    groups = {}
    for limit in (1, 80, 2000):
        limits = [r for r in rows if r["limit_ms"] == limit]
        groups[str(limit)] = dict(decisions=len(limits), live_statuses=dict(Counter(r["status"] for r in limits)),
                                  agreements=sum(r["status"] == r["expected_status"] for r in limits),
                                  launches=sum(r["launches"] for r in limits))
    disagreements = [dict(case=r["case"], limit_ms=r["limit_ms"], expected=r["expected_status"], status=r["status"])
                     for r in rows if r["expected_status"] != r["status"]]
    extremes = groups["1"]["live_statuses"] == {TLE: 7} and groups["2000"]["live_statuses"] == {AC: 6, WA: 1}
    metrics = {k: sum(r.get(k, 0) for r in rows) for k in
               ("launches", "round_trip_ns", "handler_elapsed_ns", "native_wall_ms", "reported_cpu_ns")}
    return dict(frozen_commit=FREEZE, reference_sha256=file_hash(PROBES / "evidence/gce/cloud.json"),
                slots=placements, scales=[w.scale.as_integer_ratio() for w in profile], probe_launches=360,
                ample_launches=105, full_launches=315, live=metrics, by_limit=groups, decisions=rows,
                disagreements=disagreements, completed_stdout_gold_differences=gold_differences,
                extreme_verdicts_passed=extremes, passed=extremes and not disagreements and not gold_differences)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", type=Path, default=HERE / "evidence")
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    text = json.dumps(replay(args.evidence), indent=2, sort_keys=True) + "\n"
    path = HERE / "results.json"
    if args.write:
        path.write_text(text)
    else:
        require(path.read_text() == text, "report differs from verified native receipts")
    print("Verified the five enrolled workers, 360 probes, 105 ample runs, 21 live decisions and cleanup.")
