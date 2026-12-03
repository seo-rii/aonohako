"""Replay the two preregistered clocks after the data custodian releases both journals."""
import argparse
from collections import defaultdict
from fractions import Fraction
from hashlib import sha256
from io import BytesIO
import importlib.util
import json
from pathlib import Path
import re
from statistics import median

from verify import HERE, verify


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def comparison(estimate, reference):
    if estimate is None or reference is None:
        return {"status": "Unavailable", "within_30": False}
    ratio = Fraction(estimate, reference)
    return dict(estimate_ns=list(Fraction(estimate).as_integer_ratio()), error=list((ratio - 1).as_integer_ratio()),
                within_30=Fraction(7, 10) <= ratio <= Fraction(13, 10))


def score(evidence, released_by):
    if not __debug__ or not re.fullmatch(r"[0-9a-f]{40}", released_by):
        raise ValueError("Supply the full published release-decision commit with Python assertions enabled")
    release = json.loads((evidence / "release.json").read_bytes())
    if release["commit"] != released_by:
        raise ValueError("release decision does not match the published evidence")
    reg, meta = verify(HERE)
    registration_sha = sha256((HERE / "registration.json").read_bytes()).hexdigest()
    freeze = json.loads((evidence / "freeze.json").read_bytes())["commit"]
    live = module("long_live", HERE.parent / "component-long-native/replay.py")
    shared = live.common
    cloud, gce = evidence / "cloud", evidence / "gce"
    for filename, digest in shared.read(evidence / "sha256.json").items():
        assert shared.digest((evidence / filename).read_bytes()) == digest
    observations = live.cloud(cloud, reg, meta, freeze, registration_sha)
    enrolled = shared.read(cloud / "enrollment.json")
    base = {}
    for row in shared.lines(cloud / "http.jsonl.gz"):
        name = row["phase"]
        if row["slot"] != 0 or row["path"] != "/execute" or name in base:
            continue
        base[name] = (None, None)
        if row.get("transport_error") or row["http_status"] != 200 or row["response_instance"] != enrolled[0]["instance"]:
            continue
        assert row["request_sha256"] == meta[name]["request_sha256"]
        term = shared._terminal(BytesIO(row["response_body"].encode()))
        if term["status"] == "Accepted" and row["output_matches_oracle"]:
            base[name] = (shared.require_match(term, meta[name])["wait_target_ns"], row["elapsed_ns"])

    identity = shared.read(gce / "identity.json")
    kernel, worker = identity["kernel"], identity["worker"]
    assert identity["runtime"] == "ordinary" and worker["affinity"] == [1]
    assert kernel["cpu1_thread_siblings"] == "1" and kernel["models"] == ["AMD EPYC 7B13"]
    assert (identity["freeze"], identity["registration_sha256"]) == (freeze, registration_sha)
    assert all(identity[k] == reg[k] for k in ("server_sha256", "runtime_bundle_sha256", "request_manifest_sha256"))
    platform = shared.read(gce / "platform.json")
    assert platform["cpu_platform"] == "AMD Milan" and platform["threads_per_core"] == 1
    assert platform["oci_source_manifest_sha256"] == reg["image"].split("@sha256:")[1]
    removed = shared.read(gce / "independent-deletion.json")
    assert removed["results"] == {"disks": 404, "instances": 404} and removed["private_key_removed"]
    samples = defaultdict(list)
    schedule = ((rep, name) for rep in range(1, reg["gce_repeats"] + 1) for name in sorted(meta,
                key=lambda n: sha256(f"{reg['gce_order']}/{rep}/{n}".encode()).digest()))
    frames = zip(schedule, shared.lines(gce / "trials.jsonl.gz"), shared.lines(gce / "raw-sse.jsonl.gz"), strict=True)
    for ordinal, ((rep, name), row, frame) in enumerate(frames, 1):
        case = meta[name]
        assert (row["case"], row["rep"], row["ordinal"], frame["ordinal"]) == (name, rep, ordinal, ordinal)
        assert row["boot_id"] == kernel["boot_id"] and row["worker_nonce"] == worker["worker_nonce"]
        assert all(row[k] == case[k] for k in ("input_sha256", "request_sha256", "expected_sha256"))
        assert row["artifacts"] == case["artifact_digests"]
        raw = frame["response_body"].encode()
        assert shared.digest(raw) == row["sse_sha256"]
        if row["valid"]:
            audit = shared.require_match(shared._terminal(BytesIO(raw)), case)
            assert audit == row["accounting"] and audit["wait_target_ns"] == row["cpu_ns"]
            samples[name].append(row["cpu_ns"])
    results, ratios = {}, []
    for name in meta:
        ordinary, http_ns = base.get(name, (None, None))
        ref = median(samples[name]) if len(samples[name]) == 7 else None
        sdk = observations[name]
        ratio = Fraction(sdk["caller_ns"], http_ns) if http_ns and sdk["status"] == "Accepted" else None
        results[name] = dict(reference_ns=ref, samples=len(samples[name]), language=meta[name]["language"],
            ordinary=comparison(ordinary, ref), startup=comparison(sdk.get("cpu"), ref),
            caller_to_single_http=ratio.as_integer_ratio() if ratio else None)
        if ratio and name != reg["case_order"][0]:
            ratios.append(ratio)
    return dict(cases=results, total=len(results), passed={key: sum(v[key]["within_30"] for v in results.values())
                for key in ("ordinary", "startup")}, cached_caller_ratio_median=median(ratios).as_integer_ratio() if ratios else None,
                cached_pairs=len(ratios), cold_case=reg["case_order"][0])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--released-by", required=True)
    args = parser.parse_args()
    print(json.dumps(score(args.evidence, args.released_by), indent=2, sort_keys=True))
