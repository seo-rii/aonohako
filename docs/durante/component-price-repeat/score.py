"""Replay the registered price comparison against the ordinary, CPU-pinned references."""
import base64
from collections import Counter, defaultdict
from fractions import Fraction
import gzip
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
from statistics import median


HERE = Path(__file__).resolve().parent
STUDIES = HERE.parent
LIVE = STUDIES / "component-live-clock"
FREEZE = "5864a12b3c2ace258be0aa6dbced6b2b3fdebd83"
TOLERANCE = Fraction(3, 10)
POST = Fraction(39, 40)


def read(path):
    return json.loads(path.read_bytes())


def checked(path, digest, *, compressed=False):
    data = path.read_bytes()
    if compressed:
        data = gzip.decompress(data)
    if sha256(data).hexdigest() != digest:
        raise ValueError(f"unexpected content at {path.name}")
    return data


def module(name, directory):
    spec = importlib.util.spec_from_file_location(name, directory)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def references(plan):
    historical = json.loads(checked(LIVE / "registration.json", plan["parent_registration_sha256"]))
    cloud = LIVE / "evidence/cloud"
    binaries = json.loads(checked(cloud / "artifacts.json", plan["compiler_artifacts_sha256"]))
    compiled = json.loads(checked(cloud / "compiled.json", plan["compiler_manifest_sha256"]))
    checked(LIVE / "evidence/cloud-compiler-attempt/compile-http.jsonl", plan["compiler_http_sha256"])
    gce = LIVE / "evidence/gce"
    audit = json.loads(checked(gce / "audit.json", plan["gce_audit_sha256"]))
    raw = checked(gce / "trials.jsonl.gz", plan["gce_trials_sha256"], compressed=True)
    assert audit["receipts_sha256"]["trials.jsonl"] == plan["gce_trials_sha256"]
    assert audit["artifacts_sha256"] == plan["compiler_artifacts_sha256"]
    groups = defaultdict(list)
    for line in raw.splitlines():
        row = json.loads(line)
        if row["case"] in plan["cases"]:
            groups[row["case"]].append(row)

    archive = checked(cloud / "http.jsonl.gz",
                      "c7ab9adbb5740a9950f4ff2947014ebdb37626e36d38d8a138389835283617e9", compressed=True)
    wire = defaultdict(set)
    for line in archive.splitlines():
        row = json.loads(line)
        if row["path"] == "/execute" and row["case"] in plan["cases"] and row["scenario"] == "sdk/" + row["case"]:
            wire[row["case"]].add(row["request_sha256"])
    expected = {}
    for case in plan["case_order"]:
        spec = plan["cases"][case]
        assert wire[case] == {spec["raw_http_request_sha256"]}
        assert all(spec[k] == v for k, v in historical["cases"][case].items())
        files = {b["name"]: sha256(base64.b64decode(b["data_b64"], validate=True)).hexdigest()
                 for b in binaries[case]}
        assert files == spec["artifacts"] == compiled["cases"][case]["files"]
        samples = groups[case]
        assert [r["rep"] for r in samples] == list(range(1, 8))
        for r in samples:
            assert r["mode"] == "ordinary" and r["valid"] and r["selected_source"] == "wait_rusage"
            assert r["status"] == "Accepted" and r["exit_code"] == 0 and r["verdict_source"] == "stdout"
            assert r["worker_nonce"] == audit["worker_nonce"] and r["boot_id"] == audit["boot_id"]
            assert r["artifacts"] == files and r["stdout_sha256"] == spec["expected_sha256"]
            assert r["artifacts_sha256"] == plan["compiler_artifacts_sha256"] and r["compile_instance"] == compiled["instance"]
            assert r["wait_user_ns"] + r["wait_system_ns"] - r["rusage_baseline_ns"] == r["cpu_ns"]
        values = [r["cpu_ns"] for r in samples]
        assert values == spec["gce_cpu_ns"] and median(values) == spec["gce_median_ns"] == audit["medians"][case]["cpu_ns"]
        expected[case] = median(values)
    return expected


def enroll(plan, evidence):
    workers = read(evidence / "enrollment.json")
    gone = read(evidence / "independent-deletion.json")
    assert len(workers) == len(gone) == plan["workers"] == 5
    nonces = [worker["instance"] for worker in workers]
    assert len(set(nonces)) == 5 and not set(nonces).intersection(plan["prior_processes"])
    for slot, (w, d) in enumerate(zip(workers, gone, strict=True)):
        assert w["slot"] == d["slot"] == slot and w["freeze"] == FREEZE
        assert w["service"] == d["name"] and w["uid"] == d["uid"] and d["deleted_http"] == 404
        assert w["absent_before"] and w["unauthenticated_status"] in (401, 403)
        assert len(w["revisions"]) == 1 and d["revisions"] == [dict(w["revisions"][0], deleted_http=404)]
        assert w["settings"] == dict(cpu="1", memory="2Gi", boost=False, gen2=True, concurrency=1,
                                     max_instances=1, operator_profile="standard-v1")
        install = w["install"]
        assert install["server_sha256"] == plan["server_sha256"] and install["pinned_cpu"] == min(install["available_affinity"])
        assert install["panel_sha256"] == plan["calibration_panel_sha256"] and install["runtime_sha256"] == plan["runtime_bundle_sha256"]
    return nonces


def boot_rates(body, ref):
    probes, total = body["component_probes"], body["probes"]
    assert body["runtime_profile"] == "standard-v1" and body["thp_disabled"] == 1 and body["pypy_nursery_bytes"] == 4194304
    assert body["reference_sha256"] == "59509e48287d0eefed16f42d13f1fd24bac33166625876ae6d19d60cb369071b"
    assert set(probes) == set(total) == set(ref) and len(probes) == 24
    for name, samples in probes.items():
        assert len(samples) == 3 and [r["user_ns"] + r["system_ns"] for r in samples] == total[name]
    rates = {}
    for field in ("user_ns", "system_ns"):
        finite = sorted(Fraction(ref[name][field], mid) for name, samples in probes.items()
                        if (mid := median(r[field] for r in samples)) > 0)
        assert len(finite) >= 13
        rates[field] = (finite[11] + finite[12]) / 2
    return rates


def summarize(ratios):
    errors = {name: ratio-1 for name, ratio in ratios.items()}
    worst = max(errors, key=lambda name: abs(errors[name]))
    return {"completed": len(errors), "within_30": sum(abs(e) <= TOLERANCE for e in errors.values()),
            "median_absolute_pct": float(100 * median(abs(e) for e in errors.values())),
            "worst_case": worst, "worst_signed_pct": float(100 * errors[worst])}


def replay():
    plan = read(HERE / "registration.json")
    checked(HERE / "capture.py", plan["capture_sha256"])
    assert plan["candidate_post_factor"] == list(POST.as_integer_ratio()) and plan["clock"] == "component-target-v1"
    truth = references(plan)
    ref = json.loads(checked(LIVE / "evidence/cloud/component_reference.json",
                             plan["component_reference_sha256"]))["medians"]
    models = module("global_price_base", STUDIES / "component-target-baseline/score.py")
    evidence = HERE / "evidence"
    hashes = read(evidence / "sha256.json")
    required = {"http.jsonl.gz", "enrollment.json", "independent-deletion.json", "block-decisions.json"}
    assert set(hashes) == required
    for name, digest in hashes.items():
        checked(evidence / name, digest)
    nonces = enroll(plan, evidence)
    traces = defaultdict(lambda: defaultdict(list))
    rates = {}
    count = Counter()
    phases = []
    stream = gzip.decompress((evidence / "http.jsonl.gz").read_bytes())
    for i, line in enumerate(stream.splitlines(), 1):
        row = json.loads(line)
        path, slot, case = row["path"], row["slot"], row["phase"]
        count[path] += 1
        assert row["ordinal"] == i and row["response_instance"] == nonces[slot]
        if path == "/internal/worker-instance":
            assert row["http_status"] == 204 and row["expected_instance"] is None
            continue
        assert row["http_status"] == 200 and row["expected_instance"] == nonces[slot]
        if path == "/internal/clock-probes":
            assert case == "warmup" and slot not in rates
            rates[slot] = boot_rates(row["body"], ref)
            continue
        assert path == "/execute" and row["block"] == 0 and case in truth
        if not phases or phases[-1] != case:
            phases.append(case)
        spec = plan["cases"][case]
        assert row["request_sha256"] == spec["raw_http_request_sha256"] and row["raw_limit_ms"] == plan["raw_watchdog_ms"]
        assert row["stdin_sha256"] == spec["input_sha256"] and row["expected_stdout_sha256"] == spec["expected_sha256"]
        term = row["terminal"]
        assert term["status"] == "Accepted" and term["exit_code"] == 0 and term["verdict_source"] == "stdout"
        assert row["output_matches_oracle"] and row["stdout_sha256"] == spec["expected_sha256"]
        a = term["cpu_accounting"]
        assert a["selected_source"] == "wait_rusage" and 0 < a["wait_target_ns"] == term["cpu_time_ns"] <= 12_000_000_000
        assert row["rep"] == len(traces[case][slot])
        traces[case][slot].append(a)
    assert len(rates) == 5 and phases == plan["case_order"]
    decisions = read(evidence / "block-decisions.json")
    assert [d["case"] for d in decisions] == phases
    ratios = {kind: {} for kind in ("raw", "v1", "adjusted")}
    results = {}
    for d in decisions:
        case = d["case"]
        assert d["launches"] == 15 and d["restarts"] == 0 and d["instances"] == nonces
        assert d["original_request_sha256"] == plan["cases"][case]["original_request_sha256"]
        assert d["status"] == "Accepted" and d["within_limit"] and d["clock"] == plan["clock"]
        runs = traces[case]
        v1 = models.fleet(runs, rates, target=True) * Fraction(*plan["sdk_factor"])
        assert v1 == Fraction(*d["reference_cpu_ns"])
        raw = sorted(median(r["wait_target_ns"] for r in rows) for rows in runs.values())[1]
        entry = {"gce_ns": truth[case], "sdk_wall_ns": d["elapsed_ns"]}
        for label, estimate in (("raw", raw), ("v1", v1), ("adjusted", v1 * POST)):
            ratio = Fraction(estimate, truth[case])
            ratios[label][case] = ratio
            entry[label] = {"ns": estimate.as_integer_ratio(), "signed_error_pct": float(100 * (ratio-1)),
                            "within_30": abs(ratio-1) <= TOLERANCE}
        results[case] = entry
    assert count == {"/execute": 120, "/internal/worker-instance": 90, "/internal/clock-probes": 5}
    prior = module("global_price_sensitivity", STUDIES / "component-native-holdout/sensitivity.py").managed_ratios(STUDIES)
    native = read(STUDIES / "component-native-holdout/results.json")["cases"]
    prior.update({"native/"+case: Fraction(*row["estimate_ns"]) / row["gce_ns"] for case, row in native.items()})
    assert len(prior) == 102
    return {"cases": results, "http": dict(count), "fresh": {k: summarize(v) for k, v in ratios.items()},
            "prior_102": {"v1": summarize(prior), "adjusted": summarize({k: v*POST for k, v in prior.items()})}}


if __name__ == "__main__":
    print(json.dumps(replay(), sort_keys=True, indent=2))
