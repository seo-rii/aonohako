"""Verify bound Cloud Run and GCE receipts and export per-case scoring observations."""

import argparse
from collections import Counter, defaultdict
from io import BytesIO
import importlib.util
import json
from pathlib import Path

from prepare import CASE_COUNT, GCE_ORDER, GCE_REPEATS, HERE, case_rows, packet, reference_schedule


def project(plan, manifest, registration, evidence):
    if not __debug__:
        raise ValueError("raw replay requires Python assertions")
    cases = case_rows(manifest, "input_sha256")
    meta = {case["case_id"]: case for case in cases}
    plan = json.loads(plan.read_bytes())
    reg_raw = registration.read_bytes()
    reg = json.loads(reg_raw)
    reg_sha = packet.digest(reg_raw)
    assert list(meta) == plan["case_order"] == reg["case_order"]
    assert packet.digest(manifest.read_bytes()) == plan["request_manifest_sha256"] == reg["request_manifest_sha256"]
    assert plan["gce_order"] == reg["gce_order"] == GCE_ORDER
    assert reg["gce_repeats"] == plan["gce_repeats"] == GCE_REPEATS
    schedule = list(reference_schedule(list(meta)))
    assert packet.digest("".join(f"{rep}/{name}\n" for rep, name in schedule).encode()) == plan["gce_schedule_sha256"]

    files = json.loads((evidence / "sha256.json").read_bytes())
    required = {
        "freeze.json", "cloud/enrollment.json", "cloud/http.jsonl.gz", "cloud/verified-inputs.json",
        "cloud/block-decisions.json", "cloud/independent-deletion.json", "gce/identity.json",
        "gce/platform.json", "gce/trials.jsonl.gz", "gce/raw-sse.jsonl.gz", "gce/independent-deletion.json",
    }
    for name in required:
        assert packet.digest((evidence / name).read_bytes()) == files[name], name
    freeze = json.loads((evidence / "freeze.json").read_bytes())["commit"]
    spec = importlib.util.spec_from_file_location("expanded_live_replay", HERE.parent / "component-long-native/replay.py")
    live = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(live)
    common = live.common
    cloud, gce = evidence / "cloud", evidence / "gce"
    sdk = live.cloud(cloud, reg, meta, freeze, reg_sha)
    enrolled = common.read(cloud / "enrollment.json")
    ordinary, attempts = {}, Counter()
    for row in common.lines(cloud / "http.jsonl.gz"):
        if row["path"] != "/execute":
            continue
        name = row["phase"]
        attempts[name] += 1
        assert attempts[name] <= 15 and row["request_sha256"] == meta[name]["request_sha256"]
        if row["slot"] != 0 or name in ordinary:
            continue
        ordinary[name] = None
        if (not row.get("transport_error") and row.get("http_status") == 200
                and row["response_instance"] == enrolled[0]["instance"] and row.get("output_matches_oracle")):
            terminal = common._terminal(BytesIO(row["response_body"].encode()))
            if terminal["status"] == "Accepted":
                ordinary[name] = common.require_match(terminal, meta[name])["wait_target_ns"]

    identity = common.read(gce / "identity.json")
    kernel, worker = identity["kernel"], identity["worker"]
    assert identity["runtime"] == "ordinary" and worker["affinity"] == [1]
    assert kernel["cpu1_thread_siblings"] == "1" and kernel["models"] == ["AMD EPYC 7B13"]
    assert (identity["freeze"], identity["registration_sha256"]) == (freeze, reg_sha)
    assert all(identity[k] == reg[k] for k in ("server_sha256", "runtime_bundle_sha256", "request_manifest_sha256"))
    platform = common.read(gce / "platform.json")
    assert platform["cpu_platform"] == "AMD Milan" and platform["threads_per_core"] == 1
    assert platform["oci_source_manifest_sha256"] == reg["image"].split("@sha256:")[1]
    deletion = common.read(gce / "independent-deletion.json")
    assert deletion["results"] == {"disks": 404, "instances": 404} and deletion["private_key_removed"]
    samples = defaultdict(list)
    last = 0
    for row, frame in zip(common.lines(gce / "trials.jsonl.gz"), common.lines(gce / "raw-sse.jsonl.gz"), strict=True):
        ordinal = row["ordinal"]
        assert last < ordinal <= len(schedule) and frame["ordinal"] == ordinal
        last = ordinal
        rep, name = schedule[ordinal - 1]
        assert (row["case"], row["rep"]) == (name, rep)
        case = meta[name]
        assert row["worker_nonce"] == worker["worker_nonce"] and row["boot_id"] == kernel["boot_id"]
        assert all(row[k] == case[k] for k in ("input_sha256", "request_sha256", "expected_sha256"))
        assert row["artifacts"] == case["artifact_digests"]
        raw = frame["response_body"].encode()
        assert common.digest(raw) == row["sse_sha256"]
        if row["valid"]:
            audit = common.require_match(common._terminal(BytesIO(raw)), case)
            assert audit == row["accounting"] and audit["wait_target_ns"] == row["cpu_ns"]
            samples[name].append(row["cpu_ns"])

    output = []
    for name in meta:
        estimate = sdk[name].get("cpu")
        assert estimate is None or attempts[name] == 15
        output.append(dict(case_id=name, request_sha256=meta[name]["request_sha256"], gce_samples_ns=samples[name],
                           startup_ns=estimate.as_integer_ratio() if estimate is not None else None,
                           startup_valid=estimate is not None, ordinary_valid=ordinary.get(name) is not None,
                           ordinary_ns=ordinary.get(name), cloud_execute_attempts=attempts[name]))
    assert len(output) == CASE_COUNT
    return dict(cases=output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("plan", "manifest", "registration", "evidence"):
        parser.add_argument(name, type=Path)
    print(json.dumps(project(**vars(parser.parse_args())), indent=2, sort_keys=True, allow_nan=False))
