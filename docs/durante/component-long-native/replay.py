"""Verify the live SDK decisions and their seven ordinary pinned-CPU references."""

from collections import Counter, defaultdict
from fractions import Fraction
from io import BytesIO
import json
from pathlib import Path
from statistics import median
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "component-corpus100-startup"))
import score as startup

common = startup.common


def metric(estimate, reference):
    error = estimate / reference - 1
    return {"estimate_ns": estimate.as_integer_ratio(), "signed_error_pct": float(100 * error),
            "within_30": abs(error) <= Fraction(3, 10)}


def cloud(evidence, reg, meta, freeze, reg_sha):
    enrolled = common.read(evidence / "enrollment.json")
    identities = [w["instance"] for w in enrolled]
    assert len(enrolled) == len(set(identities)) == len({w["uid"] for w in enrolled}) == reg["workers"] == 5
    deleted = common.read(evidence / "independent-deletion.json")
    for slot, (worker, receipt) in enumerate(zip(enrolled, deleted, strict=True)):
        assert worker["slot"] == receipt["slot"] == slot and worker["freeze"] == freeze and worker["absent_before"]
        assert worker["unauthenticated_status"] in (401, 403)
        assert worker["settings"] == dict(cpu="1", memory="2Gi", boost=False, gen2=True,
                                          concurrency=1, max_instances=1, operator_profile=reg["profile"])
        for part, key in (("server", "server_sha256"), ("runtime", "runtime_bundle_sha256"), ("panel", "calibration_panel_sha256")):
            assert worker["install"][part + "_sha256"] == reg[key]
        assert receipt["uid"] == worker["uid"] and receipt["name"] == worker["service"] and receipt["deleted_http"] == 404
        revision, = worker["revisions"]
        assert receipt["revisions"] == [dict(revision, deleted_http=404)]
    bind = common.read(evidence / "verified-inputs.json")
    assert (bind["freeze"], bind["registration_sha256"], bind["manifest_sha256"]) == (freeze, reg_sha, reg["request_manifest_sha256"])
    assert bind["sdk_commit"] == reg["sdk_commit"] and bind["case_order"] == reg["case_order"]
    for filename, key in (("run.py", "runner_sha256"), ("common.py", "source_inputs_sha256"), ("capture.py", "capture_sha256")):
        assert bind[key] == reg["collector_sources"][filename]
    controls = common.read(HERE.parents[2] / "python/aonohako/component_reference.json")["medians"]
    counts, observations = defaultdict(list), defaultdict(lambda: defaultdict(list))
    rates, probes, bad = {}, {}, set()
    for ordinal, row in enumerate(common.lines(evidence / "http.jsonl.gz"), 1):
        slot, name, route = row["slot"], row["phase"], row["path"]
        assert slot in range(5) and name in meta and row["ordinal"] == ordinal and row["elapsed_ns"] > 0
        assert route in ("/execute", "/internal/worker-instance", "/internal/clock-probes")
        counts[name, slot].append(route)
        if row.get("transport_error") or row["response_instance"] != identities[slot] or row["http_status"] not in (200, 204):
            bad.add(name)
            continue
        raw = row.get("response_body", "").encode()
        assert common.digest(raw) == row["response_sha256"]
        if route == "/internal/worker-instance":
            assert row["http_status"] == 204 and row["expected_instance"] is None
            continue
        assert row["expected_instance"] == identities[slot] and row["http_status"] == 200
        if route == "/internal/clock-probes":
            ctrl = json.loads(raw)
            assert name == reg["case_order"][0] and slot not in rates and ctrl["runtime_profile"] == reg["profile"]
            scale = common._scales(controls, ctrl["probes"], ctrl["component_probes"])
            rates[slot] = (scale.user, scale.system)
            probes[slot] = ctrl["probes"]
            continue
        case = meta[name]
        assert (row["request_sha256"], row["stdin_sha256"], row["expected_stdout_sha256"]) == (
            case["request_sha256"], case["input_sha256"], case["expected_sha256"])
        assert row["raw_limit_ms"] == reg["raw_watchdog_ms"]
        term = common._terminal(BytesIO(raw))
        if term["status"] != "Accepted" or not row["output_matches_oracle"]:
            bad.add(name)
            continue
        observations[name][slot].append(common.require_match(term, case))
    decisions = common.read(evidence / "block-decisions.json")
    assert [d["case"] for d in decisions] == reg["case_order"]
    observed = {}
    for i, decision in enumerate(decisions):
        name = decision["case"]
        summary = {"status": decision["status"], "launches": decision["launches"], "caller_ns": decision["elapsed_ns"]}
        observed[name] = summary
        if decision["status"] != "Accepted":
            continue
        assert name not in bad and decision["within_limit"] and decision["instances"] == identities
        assert decision["clock"] == reg["clock"] and decision["restarts"] == 0 and decision["launches"] == 15
        for slot in range(5):
            discovery = "/internal/worker-instance"
            expected = [discovery] + (["/internal/clock-probes"] if i == 0 else []) + ["/execute"] * 3 + [discovery]
            assert counts[name, slot] == expected
        args = startup.features(meta[name]["language"], observations[name], rates, probes)
        estimated = startup.price(*args)
        assert Fraction(*decision["reference_cpu_ns"]) == estimated
        summary.update(cpu=estimated, raw=Fraction(args[0]))
    return observed


def replay(folder=HERE):
    reg = common.read(folder / "registration.json")
    reg_sha = common.digest((folder / "registration.json").read_bytes())
    for name, expected in reg["source_sha256"].items():
        assert common.digest((folder / name).read_bytes()) == expected
    assert common.digest((folder / "request-manifest.json").read_bytes()) == reg["request_manifest_sha256"]
    cases = common.read(folder / "request-manifest.json")["cases"]
    meta = {c["case_id"]: c for c in cases}
    assert list(meta) == reg["case_order"] and len(meta) == len(cases)
    assert set(c["language"] for c in cases) == set(reg["languages"])
    evidence = folder / "evidence"
    for name, sha in common.read(evidence / "sha256.json").items():
        assert common.digest((evidence / name).read_bytes()) == sha
    freeze = common.read(evidence / "freeze.json")["commit"]
    refs = common.pinned(reg, meta, home=evidence / "gce", freeze=freeze, registration_sha=reg_sha)
    cloud_rows = cloud(evidence / "cloud", reg, meta, freeze, reg_sha)
    result, long_by_language = {}, Counter()
    for name, c in meta.items():
        samples, capture = refs[name], cloud_rows[name]
        captured = "cpu" in capture
        valid = len(samples) == 7 and all(isinstance(t, int) and t > 0 for t in samples)
        row = dict(language=c["language"], gce_samples_ns=samples, status=capture["status"], launches=capture["launches"],
                   caller_ns=capture["caller_ns"], valid_reference=valid, within_30=False)
        if valid:
            ref = row["gce_median_ns"] = median(samples)
            if c["language"] in ("CPP20", "RUST2024") and ref >= reg["long_reference_min_ns"]:
                long_by_language[c["language"]] += 1
            if captured:
                row.update(metric(capture["cpu"], ref), raw=metric(capture["raw"], ref))
        result[name] = row
    passed = sum(r["within_30"] for r in result.values())
    return dict(cases=result, passed=passed, total=len(cases), long_counts=dict(long_by_language),
                qualifies=passed == len(cases) and len(long_by_language) == 2)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("verification requires assertions")
    print(json.dumps(replay(), indent=2, sort_keys=True, allow_nan=False))
