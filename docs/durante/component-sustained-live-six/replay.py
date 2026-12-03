"""Verify six live SDK prices, the portable input selection and one offline limit per case."""

import argparse
from collections import Counter
from fractions import Fraction
import gzip
from hashlib import sha256
import importlib.util
from io import BytesIO
from itertools import groupby
import json
from pathlib import Path
from statistics import median
import sys


HERE = Path(__file__).resolve().parent


def replay(sdk_root, mixed_study, requests, cloud, helper_path, references):
    digest = lambda b: sha256(b).hexdigest()
    read = lambda file: json.loads(file.read_bytes())
    reg = read(HERE / "registration.json")
    assert digest((HERE / "protocol.md").read_bytes()) == reg["protocol_sha256"]
    assert digest((HERE / "selection.json").read_bytes()) == reg["selection_sha256"]
    assert digest((mixed_study / "request-manifest.json").read_bytes()) == reg["source_manifest_sha256"]
    assert digest((mixed_study / "registration.json").read_bytes()) == reg["source_registration_sha256"]
    assert digest((mixed_study / "price.py").read_bytes()) == reg["sustained_price_sha256"]
    assert digest((HERE / "request-manifest.json").read_bytes()) == reg["request_manifest_sha256"]
    assert digest(helper_path.read_bytes()) == reg["sdk_replay_support_sha256"]
    for path, sha in reg["sdk_files_sha256"].items():
        assert digest((sdk_root / path).read_bytes()) == sha, path
    spec = importlib.util.spec_from_file_location("mixed_public_clock", helper_path)
    replay_api = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(replay_api)
    sys.path.insert(0, str(sdk_root / "python"))
    from aonohako.component import ComponentFleetClock
    from aonohako.http_fleet import _terminal

    seen, first = set(), []
    for row in read(mixed_study / "request-manifest.json")["cases"]:
        if row["language"] not in seen:
            seen.add(row["language"])
            first.append(row)
    assert first == read(HERE / "request-manifest.json")["cases"]
    meta = {r["case_id"]: r for r in first}
    assert len(meta) == 6 and list(meta) == reg["case_order"]
    evidence = cloud.parent
    inventory = read(evidence / "sha256.json")
    expected_files = {"cloud/" + name for name in (
        "audit.json", "block-decisions.json", "enrollment.json", "http.jsonl.xz",
        "independent-deletion.json", "verified-inputs.json", "warmup.json",
    )} | {"first-fleet-deletion-binding.json", "freeze.json"}
    assert set(inventory) == expected_files
    assert all(digest((evidence / filename).read_bytes()) == checksum for filename, checksum in inventory.items())
    first_cloud = mixed_study / "evidence/cloud"
    first_deletion = read(evidence / "first-fleet-deletion-binding.json")
    assert first_deletion == dict(completed_cases=100, services=5, revisions=5,
                                  deletion_sha256=digest((first_cloud / "independent-deletion.json").read_bytes()))
    enroll = read(cloud / "enrollment.json")
    deleted = read(cloud / "independent-deletion.json")
    original = read(first_cloud / "enrollment.json")
    assert len(enroll) == len(deleted) == len({r["instance"] for r in enroll}) == 5
    for field in ("uid", "service", "instance"):
        assert not {r[field] for r in enroll} & {r[field] for r in original}
    for i, (worker, cleanup) in enumerate(zip(enroll, deleted, strict=True)):
        assert worker["slot"] == cleanup["slot"] == i
        assert worker["absent_before"] and worker["unauthenticated_status"] in (401, 403)
        assert worker["uid"] == cleanup["uid"] and worker["service"] == cleanup["name"]
        assert worker["settings"] == dict(cpu="1", memory="2Gi", boost=False, gen2=True, concurrency=1,
                                          max_instances=1, operator_profile=reg["profile"])
        for key, registered in (("panel", "calibration_panel_sha256"), ("runtime", "runtime_bundle_sha256"),
                                ("server", "server_sha256")):
            assert worker["install"][key + "_sha256"] == reg[registered]
        revision, = worker["revisions"]
        assert cleanup["deleted_http"] == 404 and cleanup["revisions"] == [{**revision, "deleted_http": 404}]
    bound = read(cloud / "verified-inputs.json")
    assert bound["registration_sha256"] == digest((HERE / "registration.json").read_bytes())
    assert read(evidence / "freeze.json") == dict(commit=bound["freeze"], registration_sha256=bound["registration_sha256"])
    assert bound["manifest_sha256"] == reg["request_manifest_sha256"] and bound["case_order"] == list(meta)
    assert bound["sdk_commit"] == reg["sdk_commit"] and all(w["freeze"] == bound["freeze"] for w in enroll)
    live = {item["case"]: item for item in read(cloud / "block-decisions.json")}
    assert list(live) == list(meta)
    workers = [replay_api.ArchivedWorker(i, w["instance"]) for i, w in enumerate(enroll)]
    raw_limit, common_limit = reg["raw_watchdog_ms"], reg["accepted_limit_ms"]
    clock = ComponentFleetClock(workers, raw_watchdog_ms=raw_limit, max_restarts=0, clock=reg["clock"])
    reference = read(sdk_root / "python/aonohako/component_reference.json")["medians"]
    startup = replay_api.load_formula(mixed_study.parent / "component-corpus100-startup/price.py")
    sustained = replay_api.load_formula(mixed_study / "price.py")
    gce = read(references)["cases"]
    findings = {}
    for name, block in groupby(replay_api.http_records(cloud), key=lambda x: x["phase"]):
        assert name in meta and name not in findings
        c = meta[name]
        wire = gzip.decompress((requests / (name + ".json.gz")).read_bytes())
        assert digest(wire) == c["request_sha256"]
        body = json.loads(wire)
        assert body["lang"] == c["language"] and body["limits"]["time_ms"] == raw_limit
        for w in workers:
            w.used, w.responses, w.body = 0, [], body
        counts = Counter()
        exchange_times = []
        bad = False
        for event in block:
            slot, path = event["slot"], event["path"]
            assert slot in range(5) and path in ("/internal/worker-instance", "/internal/clock-probes", "/execute")
            w = workers[slot]
            counts[slot, path] += 1
            if path == "/execute":
                assert event["rep"] == counts[slot, path] - 1
                exchange_times.append(event["elapsed_ns"])
            if event.get("transport_error") or event.get("http_status") not in (200, 204):
                bad = True
                continue
            raw = event.get("response_body", "").encode()
            assert digest(raw) == event["response_sha256"] and event["response_instance"] == w.nonce
            if path == "/internal/worker-instance":
                assert event["expected_instance"] is None and event["http_status"] == 204
                continue
            assert event["expected_instance"] == w.nonce and event["http_status"] == 200
            if path == "/internal/clock-probes":
                assert name == reg["case_order"][0] and w.calibration is None
                w.calibration = json.loads(raw)
                assert w.calibration["runtime_profile"] == reg["profile"]
                continue
            assert event["request_sha256"] == c["request_sha256"] and event["raw_limit_ms"] == raw_limit
            assert (event["stdin_sha256"], event["expected_stdout_sha256"]) == (c["input_sha256"], c["expected_sha256"])
            result = _terminal(BytesIO(raw))
            if result.get("status") != "Accepted" or digest(result.get("stdout", "").encode()) != c["expected_sha256"]:
                bad = True
            w.responses.append(result)
        receipt = live[name]
        launches = sum(counts[i, "/execute"] for i in range(5))
        item = findings[name] = dict(language=c["language"], live_status=receipt["status"], live_launches=launches,
                                     live_caller_ns=receipt["elapsed_ns"], within_30=False)
        assert receipt["clock"] == reg["clock"] and receipt["instances"] == [w.nonce for w in workers]
        assert receipt["raw_request_sha256"] == c["request_sha256"] and receipt["launches"] == launches
        if bad or receipt["status"] == "Unavailable" or any(len(w.responses) != 3 for w in workers):
            continue
        assert all(counts[i, "/internal/worker-instance"] == 2 and w.calibration is not None
                   for i, w in enumerate(workers))
        _, expected = replay_api.independent([w.responses for w in workers], [w.calibration for w in workers],
                                             reference, c["language"], startup, sustained)
        assert receipt["reference_cpu_ns"] == list(expected.as_integer_ratio())
        assert receipt["status"] == ("Accepted" if expected <= common_limit * 1_000_000 else "Time Limit Exceeded")
        samples = gce[name]["gce_samples_ns"]
        assert len(samples) == 7 and all(type(t) is int and t > 0 for t in samples)
        target = median(samples)
        assert target == gce[name]["gce_median_ns"]
        first_price = Fraction(*gce[name]["sustained"]["estimate_ns"])
        limit = max(1, target // 1_000_000)
        assert limit < raw_limit
        verdict = clock.judge(dict(body, limits=dict(body["limits"], time_ms=limit)), limit, report_time=True)
        assert verdict.reference_cpu_ns == expected and verdict.launches == 15 and verdict.restarts == 0
        assert verdict.reference_cpu_lower_bound_ns is None and verdict.within_limit == (expected <= limit * 1_000_000)
        assert verdict.status == ("Accepted" if expected <= limit * 1_000_000 else "Time Limit Exceeded")
        err = expected / target - 1
        item.update(live_cpu_ns=list(expected.as_integer_ratio()), gce_samples_ns=samples, gce_median_ns=target,
                    first_fleet_computed_ns=list(first_price.as_integer_ratio()),
                    first_fleet_error_pct=float(100 * (first_price / target - 1)),
                    median_ordinary_http_ns=median(exchange_times),
                    signed_error_pct=float(100 * err), within_30=abs(err) <= Fraction(3, 10),
                    offline_boundary=dict(common_ms=limit, status=verdict.status, launches=verdict.launches))
    assert list(findings) == reg["case_order"]
    passed = sum(r["within_30"] and r["live_status"] == "Accepted" for r in findings.values())
    return dict(cases=findings, passed=passed, total=len(meta), qualifies=passed == len(meta))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("verification requires assertions")
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("requests", type=Path)
    ap.add_argument("--sdk-root", type=Path, default=HERE.parents[2])
    ap.add_argument("--mixed-study", type=Path, default=HERE.parent / "component-long-mixed100")
    ap.add_argument("--cloud", type=Path, default=HERE / "evidence/cloud")
    ap.add_argument("--sdk-replay", type=Path)
    ap.add_argument("--pinned-results", type=Path)
    a = ap.parse_args()
    print(json.dumps(replay(a.sdk_root.resolve(), a.mixed_study.resolve(), a.requests.resolve(), a.cloud.resolve(),
                            (a.sdk_replay or a.mixed_study / "sdk_replay.py").resolve(),
                            (a.pinned_results or a.mixed_study / "results.json").resolve()), indent=2, sort_keys=True))
