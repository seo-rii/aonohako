"""Reproduce every single-mode price and paired latency difference independently."""
from collections import defaultdict
from fractions import Fraction
from hashlib import sha256
import gzip
import importlib.util
from itertools import groupby
import json
from pathlib import Path
from statistics import median


STUDY = Path(__file__).resolve().parent
ROOT = STUDY / "evidence"
PARENT = STUDY.with_name("component-live-clock")
PREVIOUS = PARENT / "evidence/cloud"
GCE = PARENT / "evidence/gce"
CPU_FIELDS = ("wait_user_ns", "wait_system_ns", "wait_minor_faults", "wait_max_rss_kb",
              "rusage_baseline_user_ns", "rusage_baseline_system_ns", "rusage_baseline_ns", "wait_target_ns")
PAGE_PRICE = Fraction(13_852_773, 9_344)


def read(path):
    return json.loads(path.read_bytes())


def digest(value):
    return sha256(value).hexdigest()


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    data = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(data)
    return data


def sample(row, scale, target, limit):
    receipt = row["terminal"]
    assert receipt["exit_code"] == 0 and receipt["status"] == "Accepted" and receipt["verdict_source"] == "stdout"
    trace = receipt["cpu_accounting"]
    assert trace["selected_source"] == "wait_rusage"
    assert all(type(trace[key]) is int and trace[key] >= 0 for key in CPU_FIELDS)
    assert row["stdout_sha256"] == digest(target["expected"]) and row["stdout_bytes"] == len(target["expected"])
    user, system = trace["wait_user_ns"], trace["wait_system_ns"]
    baseline_user, baseline_system = trace["rusage_baseline_user_ns"], trace["rusage_baseline_system_ns"]
    assert baseline_user <= user and baseline_system <= system
    assert baseline_user + baseline_system == trace["rusage_baseline_ns"]
    assert 0 < receipt["cpu_time_ns"] == trace["wait_target_ns"] == user + system - trace["rusage_baseline_ns"] <= limit * 1_000_000
    pages = min(Fraction(trace["wait_max_rss_kb"], 4), trace["wait_minor_faults"])
    return scale["user_ns"] * user + max(0, scale["system_ns"] * system - PAGE_PRICE * pages)


def replay():
    plan = read(ROOT / "confirmed-freeze.json")
    spec = STUDY / "registration.json"
    raw_reg = spec.read_bytes()
    assert digest(raw_reg) == plan["registration_sha256"]
    reg = json.loads(raw_reg)
    assert digest((STUDY / "compare.py").read_bytes()) == reg["compare_py_sha256"]
    assert digest((GCE / "audit.json").read_bytes()) == reg["gce_audit_sha256"]
    parent = PARENT
    assert digest((parent / "registration.json").read_bytes()) == reg["parent_registration_sha256"]
    packet = module("performance_packet", parent / "packet.py")
    cases = packet.read_packet(parent)
    tools = module("prior_independent_replay", PARENT / "cloud_replay.py")
    ref_file = PREVIOUS / "component_reference.json"
    assert digest(ref_file.read_bytes()) == tools.COMPONENT_REFERENCE
    calibration = read(ref_file)["medians"]
    artifact_file = PREVIOUS / "artifacts.json"
    assert digest(artifact_file.read_bytes()) == reg["compiler_artifacts_sha256"]
    artifacts = read(artifact_file)
    references = defaultdict(list)
    oracle = gzip.decompress((GCE / "trials.jsonl.gz").read_bytes())
    assert digest(oracle) == reg["gce_http_sha256"]
    for raw in oracle.splitlines():
        row = json.loads(raw)
        case = row["case"]
        if case in reg["performance_cases"]:
            assert row["valid"] is True and row["mode"] == "ordinary" and row["status"] == "Accepted"
            assert row["stdout_sha256"] == digest(cases[case]["expected"]) and row["cpu_ns"] > 0
            references[case].append(row["cpu_ns"])
    assert set(references) == set(reg["performance_cases"]) and all(len(v) == 7 for v in references.values())

    enrolled, cleanup = read(ROOT / "enrollment.json"), read(ROOT / "independent-deletion.json")
    previous_instances = {entry["instance"] for entry in read(PREVIOUS / "enrollment.json")}
    pool = reg["cloud"]
    instances, services, probe_requests = [], [], {}
    for slot, (worker, deleted) in enumerate(zip(enrolled, cleanup, strict=True)):
        assert slot == worker["slot"] == deleted["slot"] and worker["freeze"] == plan["commit"]
        assert worker["service"] == deleted["name"] and worker["uid"] == deleted["uid"]
        assert worker["absent_before"] is True and worker["unauthenticated_status"] == 403
        settings, install = worker["settings"], worker["install"]
        assert settings["boost"] == pool["boost"] and settings["concurrency"] == pool["concurrency"]
        assert int(settings["cpu"]) == pool["cpu"] and settings["memory"] == pool["memory"]
        assert settings["gen2"] is True and settings["max_instances"] == pool["max_instances"]
        assert install["server_sha256"] == reg["server_sha256"]
        assert install["runtime_sha256"] == reg["runtime_bundle_sha256"]
        assert install["panel_sha256"] == reg["calibration_panel_sha256"]
        assert deleted["deleted_http"] == 404 and len(worker["revisions"]) == len(deleted["revisions"]) == 1
        assert deleted["revisions"][0] == dict(worker["revisions"][0], deleted_http=404)
        instances.append(worker["instance"])
        services.append(worker["service"])
    assert len(set(instances)) == len(set(services)) == pool["workers"] == 5
    assert not previous_instances.intersection(instances)

    scales = {}
    by_phase = defaultdict(list)
    wall = read(ROOT / "warmup.json")
    assert set(wall) == {"serial", "parallel"} and all(type(v) is int and v > 0 for v in wall.values())
    orders = [tuple(row) for row in reg["paired_order"]]
    phases = [("warmup", "serial"), ("warmup", "parallel"), *orders]
    allowed = set(phases)
    seen_phases = []
    for number, line in enumerate(gzip.decompress((ROOT / "http.jsonl.gz").read_bytes()).splitlines(), 1):
        row = json.loads(line)
        phase = (row["phase"], row["mode"])
        seen_phases.append(phase)
        assert phase in allowed and row["ordinal"] == number
        slot, endpoint = row["slot"], row["path"]
        assert type(slot) is int and 0 <= slot < len(instances)
        assert type(row["elapsed_ns"]) is int and row["elapsed_ns"] > 0
        assert row["response_instance"] == instances[slot]
        if endpoint == "/internal/worker-instance":
            assert row["http_status"] == 204 and row["expected_instance"] is None
            assert row["request_sha256"] == row["response_sha256"] == digest(b"")
        else:
            assert row["http_status"] == 200 and row["expected_instance"] == instances[slot]
        by_phase[phase, endpoint, slot].append(row)
        if endpoint == "/internal/clock-probes":
            assert phase[0] == "warmup"
            scale_key = (phase[1], slot)
            assert scale_key not in scales
            raw = dict(row, response_body=json.dumps(row["body"], sort_keys=True))
            raw["response_sha256"] = digest(raw["response_body"].encode())
            scales[scale_key] = tools.verify_totals(raw, calibration)
            probe_requests[scale_key] = row["request_sha256"]
        elif endpoint == "/execute":
            assert phase[0] in reg["performance_cases"]
        else:
            assert endpoint == "/internal/worker-instance"
    assert [phase for phase, _ in groupby(seen_phases)] == phases
    for slot in range(pool["workers"]):
        assert scales["serial", slot] == scales["parallel", slot]
        assert probe_requests["serial", slot] == probe_requests["parallel", slot]
        for phase in allowed:
            assert len(by_phase[phase, "/internal/worker-instance", slot]) == 2
    decisions = read(ROOT / "paired-decisions.json")
    assert [(x["case"], x["mode"]) for x in decisions] == orders
    outputs = {}
    all_times, all_errors = defaultdict(list), defaultdict(list)
    for item in decisions:
        case, mode = item["case"], item["mode"]
        assert item["status"] == "Accepted" and item["launches"] == 15 and item["restarts"] == 0
        assert item["elapsed_ns"] > 0 and item["instances"] == instances
        request = packet.execute_request(case, cases[case], artifacts[case], limit_ms=reg["accepted_limit_ms"])
        assert item["original_request_sha256"] == packet.fingerprint(request)
        native = dict(request, limits=dict(request["limits"], time_ms=reg["raw_watchdog_ms"]))
        expected = digest(json.dumps(native, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode())
        medians = []
        for slot in range(5):
            rows = by_phase[(case, mode), "/execute", slot]
            assert len(rows) == 3 and all(row["request_sha256"] == expected for row in rows)
            medians.append(median(sample(row, scales[mode, slot], cases[case], reg["raw_watchdog_ms"]) for row in rows))
        estimate = sorted(medians)[1]
        assert estimate == Fraction(*item["reference_cpu_ns"])
        truth = median(references[case])
        score = 100 * (estimate - truth) / truth
        outputs.setdefault(case, {})[mode] = dict(wall_ns=item["elapsed_ns"], estimate_ns=estimate.as_integer_ratio(),
                                                      ordinary_gce_cpu_ns=truth, error_percent=float(score),
                                                      accurate=abs(score) <= 30)
        all_times[mode].append(item["elapsed_ns"])
        all_errors[mode].append(score)
    speedups = []
    for result in outputs.values():
        ratio = Fraction(result["serial"]["wall_ns"], result["parallel"]["wall_ns"])
        speedups.append(ratio)
        result["speedup"] = float(ratio)
    return {
        "cases": outputs, "runs": sum(len(values) for key, values in by_phase.items() if key[1] == "/execute"),
        "warmup_ns": wall, "median_paired_speedup": float(median(speedups)),
        "wall_ns": {mode: sum(values) for mode, values in all_times.items()},
        "accuracy": {mode: sum(abs(err) <= 30 for err in errors) for mode, errors in all_errors.items()},
        "max_abs_error_percent": {mode: float(max(map(abs, errors))) for mode, errors in all_errors.items()},
        "cloud_cleanup": cleanup, "http_rows": number,
    }


if __name__ == "__main__":
    import sys
    result = replay()
    print(json.dumps(result, indent=2, sort_keys=True))
    if result["runs"] != read(STUDY / "registration.json")["expected_target_executions"]:
        sys.exit(1)
