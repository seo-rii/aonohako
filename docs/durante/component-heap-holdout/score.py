"""Recompute eight SDK decisions and the seven-run ordinary CPU reference."""
from collections import defaultdict
from fractions import Fraction
import gzip
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
from statistics import median

import packet


HERE = Path(__file__).resolve().parent
FREEZE = "a04ecfdf319ab2ab4ad2254a7e5eae1de1dcebd1"


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def raw(path):
    content = path.read_bytes()
    return gzip.decompress(content) if path.suffix == ".gz" else content


def read(path):
    return json.loads(raw(path))


def digest(blob):
    return sha256(blob).hexdigest()


def lines(path):
    return [json.loads(line) for line in raw(path).splitlines()]


def wire(body):
    return digest(json.dumps(body, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode())


def compiler(cases, order, nonce, reg_hash, *, evidence=HERE / "evidence", freeze=FREEZE, protocol=packet):
    compiled = read(evidence / "cloud/compiled.json")
    artifacts_path = evidence / "cloud/artifacts.json.gz"
    artifacts = read(artifacts_path)
    assert compiled["freeze"] == freeze and compiled["registration_sha256"] == reg_hash
    assert compiled["slot"] == 0 and compiled["case_order"] == order and compiled["instance"] == nonce
    assert compiled["artifacts_sha256"] == digest(raw(artifacts_path))
    source = evidence / "cloud/compiler.jsonl.gz"
    assert compiled["compiler_journal_sha256"] == digest(raw(source))
    frames = lines(source)
    assert len(frames) == 12 and [r["ordinal"] for r in frames] == list(range(1, 13))
    used = set()
    wire_artifacts = {}
    for case in order:
        meta = compiled["cases"][case]
        assert meta["files"] == protocol.artifact_digests(cases[case], artifacts[case])
        assert meta["instance"] == nonce
        idx = meta["compile_http_ordinal"]
        assert meta["discover_before_ordinal"] == idx - 1 and meta["discover_after_ordinal"] == idx + 1
        before, response, after = frames[idx - 2:idx + 1]
        assert all(r["slot"] == 0 for r in (before, response, after))
        assert all(r["path"] == "/internal/worker-instance" and r["response_instance"] == nonce
                   and r["response_status"] == 204 for r in (before, after))
        request = protocol.compile_request(cases[case])
        assert response["path"] == "/compile" and response["response_status"] == 200
        assert response["request_sha256"] == wire(request)
        assert response["canonical_request_sha256"] == meta["compile_request_sha256"] == protocol.fingerprint(request)
        assert digest(response["response_body"].encode()) == response["response_sha256"]
        results = [json.loads(line[6:]) for frame in response["response_body"].replace("\r\n", "\n").split("\n\n")
                   if "event: result" in frame.splitlines() for line in frame.splitlines() if line.startswith("data: ")]
        terminal, = results
        assert terminal["status"] == "OK" and terminal["artifacts"] == artifacts[case]
        # The live SDK serialized keys in compile-response order. The archived
        # artifact map was written with sorted keys and has identical contents.
        wire_artifacts[case] = terminal["artifacts"]
        used.add(idx)
    assert used == {2, 5, 8, 11}
    return wire_artifacts, compiled


def pinned(order, reg, reg_hash, cases, artifacts, compiled, *, evidence=HERE / "evidence", freeze=FREEZE, protocol=packet):
    folder = evidence / "gce"
    audit = read(folder / "audit.json")
    assert audit["freeze"] == freeze and audit["registration_sha256"] == reg_hash
    assert audit["rows"] == 7 * len(order) and audit["qualifying_cases"] == len(order)
    assert audit["artifacts_sha256"] == compiled["artifacts_sha256"] and audit["compile_instance"] == compiled["instance"]
    assert audit["server_sha256"] == reg["server_sha256"] and audit["runtime_bundle_sha256"] == reg["runtime_bundle_sha256"]
    assert audit["cleanup"] == {"instances": 404, "disks": 404}
    for name, expected in audit["receipts_sha256"].items():
        filename = name + ".gz" if name == "trials.jsonl" else name
        assert digest(raw(folder / filename)) == expected
    kernel = read(folder / "identity.json")["kernel"]
    assert kernel["affinity"] == [1] and kernel["cpu1_thread_siblings"] == "1" and kernel["models"] == ["AMD EPYC 7B13"]
    platform = read(folder / "platform.json")
    assert platform["threads_per_core"] == 1 and platform["machine_type"] == "n2d-standard-4" and platform["cpu_platform"] == "AMD Milan"
    receipt = read(folder / "independent-deletion.json")
    assert receipt["results"] == audit["cleanup"] and receipt["private_key_removed"] is True
    schedule = [(rep, case) for rep in range(1, 8) for case in order]
    timings = defaultdict(list)
    for i, (row, (rep, case)) in enumerate(zip(lines(folder / "trials.jsonl.gz"), schedule, strict=True), 1):
        assert (row["ordinal"], row["rep"], row["case"]) == (i, rep, case)
        assert row["mode"] == "ordinary" and row["valid"] and row["status"] == "Accepted" and row["verdict_source"] == "stdout"
        assert row["boot_id"] == audit["boot_id"] and row["worker_nonce"] == audit["worker_nonce"]
        assert row["server_sha256"] == reg["server_sha256"] and row["artifacts_sha256"] == compiled["artifacts_sha256"]
        assert row["artifacts"] == compiled["cases"][case]["files"]
        assert row["request_sha256"] == protocol.fingerprint(protocol.execute_request(case, cases[case], artifacts[case], limit_ms=12000))
        assert not row["stdout_truncated"] and row["stdout_sha256"] == reg["cases"][case]["expected_sha256"]
        assert row["selected_source"] == "wait_rusage"
        cpu = row["wait_user_ns"] + row["wait_system_ns"] - row["rusage_baseline_ns"]
        assert 0 < cpu == row["cpu_ns"] == row["accounting"]["wait_target_ns"]
        timings[case].append(cpu)
    return {case: median(values) for case, values in timings.items()}


def replay(directory=HERE, freeze=FREEZE, protocol=packet, expected_cases=8):
    evidence = directory / "evidence"
    reg_path = directory / "registration.json"
    reg = read(reg_path)
    assert digest((directory / "packet.py").read_bytes()) == reg["packet_sha256"]
    cases, order = protocol.read_packet(directory), reg["case_order"]
    assert set(cases) == set(order) and len(order) == expected_cases
    manifest = read(evidence / "sha256.json")
    assert set(manifest) == {str(p.relative_to(evidence)) for p in evidence.glob("*/*") if p.is_file()}
    for name, value in manifest.items():
        assert digest((evidence / name).read_bytes()) == value
    cloud = evidence / "cloud"
    workers, deleted = read(cloud / "enrollment.json"), read(cloud / "independent-deletion.json")
    nonces = [w["instance"] for w in workers]
    assert len(set(nonces)) == len(workers) == len(deleted) == 5
    for i, (w, d) in enumerate(zip(workers, deleted, strict=True)):
        assert w["slot"] == d["slot"] == i and w["uid"] == d["uid"] and w["service"] == d["name"]
        assert w["freeze"] == freeze and d["deleted_http"] == 404 and len(w["revisions"]) == 1
        assert d["revisions"] == [dict(w["revisions"][0], deleted_http=404)]
        assert w["install"]["server_sha256"] == reg["server_sha256"] and w["install"]["runtime_sha256"] == reg["runtime_bundle_sha256"]
    reg_hash = digest(reg_path.read_bytes())
    artifacts, compiled = compiler(cases, order, nonces[0], reg_hash, evidence=evidence, freeze=freeze, protocol=protocol)
    truth = pinned(order, reg, reg_hash, cases, artifacts, compiled, evidence=evidence, freeze=freeze, protocol=protocol)
    journal = cloud / "http.jsonl.gz"
    inspector = load(directory.parent / "component-control-transfer/replay.py", "fixed_boot_controls")
    study = directory.name
    inspector.INPUTS[study] = digest(raw(journal)), manifest["cloud/enrollment.json"]
    inspector.STUDIES[study] = "cloud"
    reference = inspector.references(directory.parent / "component-live-clock/evidence/cloud")
    boot = inspector.receipts(cloud, study, reference)
    rates = {slot: inspector.fit(reference, actual, tuple(reference)) for slot, _, actual in boot}
    pricing = load(directory.parent / "component-target-baseline/score.py", "registered_pricing")
    groups = defaultdict(lambda: defaultdict(list))
    wire_ids = {k: wire(protocol.execute_request(k, cases[k], artifacts[k], limit_ms=reg["raw_watchdog_ms"])) for k in order}
    for ordinal, row in enumerate(lines(journal), 1):
        slot = row["slot"]
        assert row["ordinal"] == ordinal and row["response_instance"] == nonces[slot]
        if row["path"] == "/internal/worker-instance":
            assert row["expected_instance"] is None and row["http_status"] == 204
            continue
        assert row["expected_instance"] == nonces[slot] and row["http_status"] == 200
        if row["path"] == "/internal/clock-probes":
            continue
        case = row["phase"]
        assert row["path"] == "/execute" and row["rep"] == len(groups[case][slot]) and row["block"] == 0
        assert row["request_sha256"] == wire_ids[case] and row["raw_limit_ms"] == reg["raw_watchdog_ms"]
        assert row["stdin_sha256"] == reg["cases"][case]["input_sha256"] and row["output_matches_oracle"] is True
        assert row["stdout_sha256"] == reg["cases"][case]["expected_sha256"] and row["stdout_bytes"] == len(cases[case]["expected"])
        receipt = row["terminal"]
        assert receipt["status"] == "Accepted" and receipt["exit_code"] == 0 and receipt["verdict_source"] == "stdout"
        audit = receipt["cpu_accounting"]
        assert audit["selected_source"] == "wait_rusage" and 0 < audit["wait_target_ns"] == receipt["cpu_time_ns"]
        groups[case][slot].append(audit)
    decisions = read(cloud / "block-decisions.json")
    results = {}
    for case, d in zip(order, decisions, strict=True):
        assert d["case"] == case and d["clock"] == reg["clock"] and d["instances"] == nonces and d["restarts"] == 0 and d["launches"] == 15
        assert d["original_request_sha256"] == protocol.fingerprint(protocol.execute_request(case, cases[case], artifacts[case], limit_ms=reg["accepted_limit_ms"]))
        estimate = pricing.fleet(groups[case], rates, target=True) * Fraction(*reg["factor"])
        assert Fraction(*d["reference_cpu_ns"]) == estimate and d["status"] == "Accepted" and d["within_limit"]
        error = 100 * (estimate / truth[case] - 1)
        results[case] = dict(estimated_ns=estimate.as_integer_ratio(), reference_ns=truth[case],
                             signed_error_pct=float(error), within_30=abs(error) <= 30, sdk_wall_ms=d["elapsed_ns"] / 1e6)
    errors = [abs(row["signed_error_pct"]) for row in results.values()]
    return dict(cases=results, within_30=sum(r["within_30"] for r in results.values()), median_absolute_pct=median(errors),
                worst_absolute_pct=max(errors), native_gce_runs=len(order) * 7, native_cloud_runs=len(order) * 15, clock=reg["clock"])


if __name__ == "__main__":
    print(json.dumps(replay(), sort_keys=True, indent=2, allow_nan=False))
