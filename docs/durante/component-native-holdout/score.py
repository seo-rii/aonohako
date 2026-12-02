"""Replay both compiler sponsors, the native cohort and its pinned GCE comparison."""
from collections import defaultdict
from fractions import Fraction
import gzip
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
from statistics import median

import packet
from sensitivity import feasible, managed_ratios


HERE = Path(__file__).resolve().parent
STUDIES = HERE.parent
EVIDENCE = HERE / "evidence"
FREEZE = "5303ae5f5a9b0df4abe4e71ca287c172179818eb"


def load(name, relative):
    spec = importlib.util.spec_from_file_location(name, STUDIES / relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def blob(path):
    data = path.read_bytes()
    return gzip.decompress(data) if path.suffix == ".gz" else data


def read(path):
    return json.loads(blob(path))


def rows(path):
    return [json.loads(line) for line in blob(path).splitlines()]


def digest(data):
    return sha256(data).hexdigest()


def wire(request):
    return digest(json.dumps(request, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode())


def verify_deletion(worker, deleted):
    assert worker["freeze"] == FREEZE and worker["service"] == deleted["name"] and worker["uid"] == deleted["uid"]
    assert deleted["deleted_http"] == 404 and len(worker["revisions"]) == 1
    assert deleted["revisions"] == [dict(worker["revisions"][0], deleted_http=404)]


def compiled(reg, reg_hash, cases, workers):
    cloud = EVIDENCE / "cloud"
    meta = read(cloud / "compiled.json")
    assert meta["freeze"] == FREEZE and meta["registration_sha256"] == reg_hash and meta["case_order"] == reg["case_order"]
    assert meta["sponsors"]["cpp"]["instance"] == workers[0]["instance"]
    assert meta["sponsors"]["rust"]["instance"] not in {w["instance"] for w in workers}
    live_artifacts = {}
    for lang, sponsor in meta["sponsors"].items():
        worker = workers[0] if lang == "cpp" else read(cloud / "rust-compiler.json")
        if lang == "rust":
            verify_deletion(worker, read(cloud / "rust-deletion.json")[0])
        assert sponsor["image"] == reg["compiler_images"][lang] and sponsor["instance"] == worker["instance"]
        assert sponsor["uid"] == worker["uid"] and sponsor["revision"] == worker["revisions"][0]
        path = cloud / ("compiler-" + lang + ".jsonl.gz")
        assert digest(blob(path)) == meta["compiler_journal_sha256"][lang]
        journal = rows(path)
        assert [r["ordinal"] for r in journal] == list(range(1, 7))
        used = set()
        for name in reg["case_order"]:
            if name.split("-", 1)[0] != lang:
                continue
            build = meta["cases"][name]
            assert build["image"] == sponsor["image"] and build["instance"] == sponsor["instance"] and build["sponsor"] == lang
            i = build["compile_http_ordinal"]
            assert (build["discover_before_ordinal"], build["discover_after_ordinal"]) == (i - 1, i + 1)
            before, response, after = journal[i - 2:i + 1]
            assert all(r["image"] == sponsor["image"] and r["sponsor"] == lang and r["slot"] == 0 for r in (before, response, after))
            assert all(r["path"] == "/internal/worker-instance" and r["response_instance"] == sponsor["instance"]
                       and r["response_status"] == 204 for r in (before, after))
            request = packet.compile_request(cases[name])
            assert response["path"] == "/compile" and response["response_status"] == 200
            assert wire(request) == response["request_sha256"] and response["canonical_request_sha256"] == packet.fingerprint(request)
            assert build["compile_request_sha256"] == response["canonical_request_sha256"]
            assert digest(response["response_body"].encode()) == response["response_sha256"]
            terminal, = [json.loads(line[6:]) for frame in response["response_body"].replace("\r\n","\n").split("\n\n")
                         if "event: result" in frame.splitlines() for line in frame.splitlines() if line.startswith("data: ")]
            assert terminal["status"] == "OK"
            assert packet.artifact_digests(cases[name], terminal["artifacts"]) == build["files"]
            live_artifacts[name] = terminal["artifacts"]
            used.add(i)
        assert used == {2, 5}
    assert set(live_artifacts) == packet.CASES
    stored = (json.dumps(live_artifacts, sort_keys=True) + "\n").encode()
    assert digest(stored) == meta["artifacts_sha256"]
    return meta, live_artifacts


def pinned(reg, reg_hash, meta, artifacts, cases):
    folder = EVIDENCE / "gce"
    audit = read(folder / "audit.json")
    assert audit["artifacts_sha256"] == meta["artifacts_sha256"] and audit["server_sha256"] == reg["server_sha256"]
    assert audit["registration_sha256"] == reg_hash and audit["freeze"] == FREEZE and audit["rows"] == 42
    sponsors = {key: sponsor["instance"] for key, sponsor in meta["sponsors"].items()}
    assert audit["compile_instances"] == sponsors and audit["cleanup"] == {"instances": 404, "disks": 404}
    assert audit["qualifying_cases"] == 6
    for name, value in audit["receipts_sha256"].items():
        path = folder / (name + ".gz" if name.endswith(".jsonl") else name)
        assert digest(blob(path)) == value
    identity = read(folder / "identity.json")
    platform = read(folder / "platform.json")
    assert identity["runtime"] == "ordinary" and identity["kernel"]["affinity"] == [1]
    assert identity["kernel"]["cpu1_thread_siblings"] == "1" and identity["kernel"]["models"] == ["AMD EPYC 7B13"]
    assert platform["cpu_platform"] == "AMD Milan" and platform["threads_per_core"] == 1 and platform["machine_type"] == "n2d-standard-4"
    assert platform["oci_source_manifest_sha256"] == reg["image"].split("@sha256:")[1]
    deletion = read(folder / "independent-deletion.json")
    assert deletion["results"] == audit["cleanup"] and deletion["private_key_removed"]
    sample = defaultdict(list)
    order = reg["case_order"]
    for count, row in enumerate(rows(folder / "trials.jsonl.gz")):
        case = order[count % len(order)]
        assert (row["ordinal"], row["rep"], row["case"]) == (count + 1, count // len(order) + 1, case)
        assert row["worker_nonce"] == audit["worker_nonce"] and row["boot_id"] == audit["boot_id"]
        assert row["artifacts_sha256"] == meta["artifacts_sha256"] and row["compiler_instance"] == sponsors[case.split("-", 1)[0]]
        assert row["compile_instances"] == sponsors and row["artifacts"] == meta["cases"][case]["files"]
        assert row["request_sha256"] == packet.fingerprint(packet.execute_request(case, cases[case], artifacts[case], limit_ms=12000))
        assert row["mode"] == "ordinary" and row["valid"] and row["status"] == "Accepted" and row["exit_code"] == 0
        assert row["selected_source"] == "wait_rusage" and not row["stdout_truncated"] and row["stdout_sha256"] == reg["cases"][case]["expected_sha256"]
        assert 0 < row["cpu_ns"] == row["wait_user_ns"] + row["wait_system_ns"] - row["rusage_baseline_ns"] == row["accounting"]["wait_target_ns"]
        sample[case].append(row["cpu_ns"])
    assert set(sample) == set(order) and all(len(v) == 7 for v in sample.values())
    return {case: median(v) for case, v in sample.items()}


def replay():
    reg = read(HERE / "registration.json")
    assert reg["packet_sha256"] == digest((HERE / "packet.py").read_bytes())
    manifest = read(EVIDENCE / "sha256.json")
    assert set(manifest) == {str(f.relative_to(EVIDENCE)) for f in EVIDENCE.glob("*/*") if f.is_file()}
    for name, expected in manifest.items():
        assert digest((EVIDENCE / name).read_bytes()) == expected
    cases = packet.read_packet(HERE)
    cloud = EVIDENCE / "cloud"
    workers = read(cloud / "enrollment.json")
    nonces = [w["instance"] for w in workers]
    assert len(workers) == len(set(nonces)) == 5
    for i, (w, d) in enumerate(zip(workers, read(cloud / "independent-deletion.json"), strict=True)):
        verify_deletion(w, d)
        assert w["slot"] == d["slot"] == i and w["install"]["server_sha256"] == reg["server_sha256"]
        assert w["install"]["runtime_sha256"] == reg["runtime_bundle_sha256"]
    abandoned = read(cloud / "interrupted-service.json")
    abandoned_deletion, = read(cloud / "interrupted-deletion.json")
    assert abandoned["absent_before"] and "instance" not in abandoned
    assert abandoned["uid"] not in {worker["uid"] for worker in workers}
    assert abandoned["uid"] == abandoned_deletion["uid"] and abandoned["service"] == abandoned_deletion["name"]
    assert abandoned_deletion["deleted_http"] == 404
    assert abandoned_deletion["revisions"] == [dict(rev, deleted_http=404) for rev in abandoned["revisions"]]
    reg_hash = digest((HERE / "registration.json").read_bytes())
    meta, artifacts = compiled(reg, reg_hash, cases, workers)
    native = pinned(reg, reg_hash, meta, artifacts, cases)
    controls = load("control_fit", "component-control-transfer/replay.py")
    pricing = load("fixed_clock", "component-target-baseline/score.py")
    journal = cloud / "http.jsonl.gz"
    controls.INPUTS["native"] = digest(blob(journal)), manifest["cloud/enrollment.json"]
    controls.STUDIES["native"] = "cloud"
    reference = controls.references(STUDIES / "component-live-clock/evidence/cloud")
    rates = {slot: controls.fit(reference, values, tuple(reference)) for slot, _, values in controls.receipts(cloud, "native", reference)}
    data = defaultdict(lambda: defaultdict(list))
    request_ids = {k: wire(packet.execute_request(k, c, artifacts[k], limit_ms=reg["raw_watchdog_ms"])) for k,c in cases.items()}
    for ordinal, row in enumerate(rows(journal), 1):
        slot = row["slot"]
        assert row["ordinal"] == ordinal and row["response_instance"] == nonces[slot]
        if row["path"] == "/internal/worker-instance":
            assert row["expected_instance"] is None and row["http_status"] == 204
            continue
        assert row["expected_instance"] == nonces[slot] and row["http_status"] == 200
        if row["path"] == "/internal/clock-probes":
            continue
        case = row["phase"]
        assert row["path"] == "/execute" and row["block"] == 0 and row["rep"] == len(data[case][slot])
        assert row["request_sha256"] == request_ids[case] and row["raw_limit_ms"] == reg["raw_watchdog_ms"]
        assert row["stdin_sha256"] == reg["cases"][case]["input_sha256"] and row["output_matches_oracle"] is True
        assert row["stdout_sha256"] == reg["cases"][case]["expected_sha256"]
        term = row["terminal"]
        assert term["status"] == "Accepted" and term["exit_code"] == 0 and term["verdict_source"] == "stdout"
        audit = term["cpu_accounting"]
        assert audit["selected_source"] == "wait_rusage" and 0 < audit["wait_target_ns"] == term["cpu_time_ns"]
        data[case][slot].append(audit)
    estimates = {}
    ratios = managed_ratios(STUDIES)
    decisions = read(cloud / "block-decisions.json")
    for case, d in zip(reg["case_order"], decisions, strict=True):
        assert d["case"] == case and d["clock"] == reg["clock"] and d["instances"] == nonces and d["launches"] == 15 and d["restarts"] == 0
        assert d["original_request_sha256"] == packet.fingerprint(packet.execute_request(case, cases[case], artifacts[case], limit_ms=reg["accepted_limit_ms"]))
        estimated = pricing.fleet(data[case], rates, target=True) * Fraction(*reg["factor"])
        assert estimated == Fraction(*d["reference_cpu_ns"]) and d["status"] == "Accepted" and d["within_limit"]
        raw_cpu = sorted(median(row["wait_target_ns"] for row in data[case][s]) for s in range(5))[1]
        ratio = estimated / native[case]
        ratios["native/" + case] = ratio
        estimates[case] = dict(estimate_ns=estimated.as_integer_ratio(), gce_ns=native[case], raw_cpu_ns=raw_cpu,
                               signed_error_pct=float(100*(ratio-1)), raw_error_pct=float(100*(Fraction(raw_cpu,native[case])-1)),
                               within_30=abs(ratio-1)<=Fraction(3,10), sdk_wall_ms=d["elapsed_ns"]/1e6)
    return dict(cases=estimates, within_30=sum(r["within_30"] for r in estimates.values()),
                median_absolute_pct=median(abs(r["signed_error_pct"]) for r in estimates.values()),
                worst_absolute_pct=max(abs(r["signed_error_pct"]) for r in estimates.values()),
                single_post_multiplier=feasible(ratios))


if __name__ == "__main__":
    print(json.dumps(replay(), sort_keys=True, indent=2, allow_nan=False))
