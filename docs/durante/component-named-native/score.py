"""Rebuild the registered comparisons from the Cloud Run and ordinary GCE receipts."""
from collections import defaultdict
from fractions import Fraction
import gzip
import importlib.util
from io import BytesIO
import json
from pathlib import Path
from statistics import median
import sys

import packet

HERE = Path(__file__).resolve().parent
STUDIES = HERE.parent
EVIDENCE = HERE / "evidence"
FREEZE = "56305c3bd58cba9c64f94b843c76f01304cacd35"
REGISTRATION_HASH = "865e2ab4bb9066b785c3ee6160ed1d868d1b970a6c255fbd2cfcfd63b1624b25"
sys.path.insert(0, str(HERE.parents[2] / "python"))
from aonohako.http_fleet import _terminal


def load(relative):
    path = STUDIES / relative
    spec = importlib.util.spec_from_file_location(path.stem + "_study", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def raw(path):
    data = path.read_bytes()
    return gzip.decompress(data) if path.suffix == ".gz" else data


def read(path):
    return json.loads(raw(path))


def rows(path):
    return [json.loads(line) for line in raw(path).splitlines()]


def wire(request):
    return packet.digest(json.dumps(request, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode())


def pinned(reg, cases, artifacts):
    folder = EVIDENCE / "gce"
    audit = read(folder / "audit.json")
    for key in ("server_sha256", "runtime_bundle_sha256", "artifacts_sha256"):
        assert audit[key] == reg[key]
    assert audit["freeze"] == FREEZE and audit["registration_sha256"] == REGISTRATION_HASH
    assert audit["rows"] == 28 and audit["qualifying_cases"] == 4
    for name, expected in audit["receipts_sha256"].items():
        path = folder / (name + ".gz" if name.endswith(".jsonl") else name)
        assert packet.digest(raw(path)) == expected
    identity = read(folder / "identity.json")
    assert identity["runtime"] == "ordinary" and identity["worker"]["affinity"] == [1]
    assert identity["kernel"]["cpu1_thread_siblings"] == "1" and identity["kernel"]["models"] == ["AMD EPYC 7B13"]
    platform = read(folder / "platform.json")
    assert platform["cpu_platform"] == "AMD Milan" and platform["threads_per_core"] == 1
    assert platform["oci_source_manifest_sha256"] == reg["image"].split("@sha256:")[1]
    deletion = read(folder / "independent-deletion.json")
    assert deletion["results"] == audit["cleanup"] == {"disks": 404, "instances": 404} and deletion["private_key_removed"]
    measurements = defaultdict(list)
    journal = rows(folder / "trials.jsonl.gz")
    for index, (name, row) in enumerate(zip(reg["case_order"] * 7, journal, strict=True)):
        c = cases[name]
        assert (row["ordinal"], row["rep"], row["case"]) == (index + 1, index // 4 + 1, name)
        assert row["mode"] == "ordinary" and row["worker_nonce"] == audit["worker_nonce"] and row["boot_id"] == audit["boot_id"]
        assert row["binary_sha256"] == packet.digest(c["binary"]) and row["input_sha256"] == packet.digest(c["input"])
        assert row["artifacts"] == packet.artifact_digests(c, artifacts[name]) and row["artifacts_sha256"] == reg["artifacts_sha256"]
        assert row["request_sha256"] == reg["cases"][name]["raw_request_sha256"]
        assert row["status"] == "Accepted" and row["exit_code"] == 0 and row["valid"] and not row["stdout_truncated"]
        assert row["stdout_sha256"] == packet.digest(c["expected"]) and row["selected_source"] == "wait_rusage"
        assert 0 < row["cpu_ns"] == row["wait_user_ns"] + row["wait_system_ns"] - row["rusage_baseline_ns"]
        measurements[name].append(row["cpu_ns"])
    return measurements


def cloud(reg, cases, artifacts):
    folder = EVIDENCE / "cloud"
    workers = read(folder / "enrollment.json")
    nonces = [w["instance"] for w in workers]
    assert len(workers) == len(set(nonces)) == len({w["uid"] for w in workers}) == 5
    assert len({w["service"] for w in workers}) == 5
    for slot, (worker, deleted) in enumerate(zip(workers, read(folder / "independent-deletion.json"), strict=True)):
        assert worker["slot"] == deleted["slot"] == slot and worker["freeze"] == FREEZE
        assert worker["install"]["server_sha256"] == reg["server_sha256"]
        assert worker["install"]["runtime_sha256"] == reg["runtime_bundle_sha256"]
        assert worker["install"]["panel_sha256"] == reg["calibration_panel_sha256"]
        assert worker["settings"] == dict(cpu="1", memory="2Gi", boost=False, gen2=True,
                                          concurrency=1, max_instances=1, operator_profile=reg["profile"])
        assert worker["absent_before"] and worker["unauthenticated_status"] == 403
        assert worker["service"] == deleted["name"] and worker["uid"] == deleted["uid"] and deleted["deleted_http"] == 404
        assert len(worker["revisions"]) == 1 and deleted["revisions"] == [dict(worker["revisions"][0], deleted_http=404)]

    controls = load("component-control-transfer/replay.py")
    reference = controls.references(STUDIES / "component-live-clock/evidence/cloud")
    path = folder / "http.jsonl.gz"
    controls.INPUTS["named"] = packet.digest(raw(path)), packet.digest(raw(folder / "enrollment.json"))
    controls.STUDIES["named"] = "cloud"
    scales = {slot: controls.fit(reference, split, tuple(reference)) for slot, _, split in controls.receipts(folder, "named", reference)}

    samples = defaultdict(lambda: defaultdict(list))
    paths = defaultdict(list)
    hashes = {key: wire(packet.execute_request(key, c, artifacts[key], limit_ms=reg["raw_watchdog_ms"]))
              for key, c in cases.items()}
    for ordinal, row in enumerate(rows(path), 1):
        slot = row["slot"]
        body = row.get("response_body", "").encode()
        paths[row["phase"], slot].append(row["path"])
        assert row["ordinal"] == ordinal and row["response_instance"] == nonces[slot]
        assert packet.digest(body) == row["response_sha256"]
        if row["path"] == "/internal/worker-instance":
            assert row["expected_instance"] is None and row["http_status"] == 204
            continue
        assert row["expected_instance"] == nonces[slot] and row["http_status"] == 200
        if row["path"] == "/internal/clock-probes":
            assert row["phase"] == "warmup" and json.loads(body) == row["body"]
            continue
        name = row["phase"]
        assert row["path"] == "/execute" and row["rep"] == len(samples[name][slot])
        assert row["request_sha256"] == hashes[name] and row["raw_limit_ms"] == reg["raw_watchdog_ms"]
        assert row["stdin_sha256"] == reg["cases"][name]["input_sha256"]
        term = _terminal(BytesIO(body))
        assert all(term[k] == v for k, v in row["terminal"].items())
        if term["status"] == "Accepted":
            assert row["output_matches_oracle"] and term["stdout"].encode() == cases[name]["expected"]
            assert term["verdict_source"] == "stdout" and term["exit_code"] == 0
            audit = term["cpu_accounting"]
            assert audit["selected_source"] == "wait_rusage" and 0 < term["cpu_time_ns"] == audit["wait_target_ns"]
        samples[name][slot].append(term)
    discovery = "/internal/worker-instance"
    for slot in range(len(workers)):
        assert paths.pop(("warmup", slot)) == [discovery, "/internal/clock-probes", discovery]
        for name in reg["case_order"]:
            assert paths.pop((name, slot)) == [discovery, *(["/execute"] * reg["launches_per_worker"]), discovery]
    assert not paths
    return samples, scales, nonces


def earlier_ratios():
    sensitivity = load("component-native-holdout/sensitivity.py")
    ratios = sensitivity.managed_ratios(STUDIES)
    native = read(STUDIES / "component-native-holdout/results.json")["cases"]
    repeat = read(STUDIES / "component-price-repeat/results.json")["cases"]
    ratios.update({"native/" + k: Fraction(*v["estimate_ns"]) / v["gce_ns"] for k, v in native.items()})
    ratios.update({"repeat/" + k: Fraction(*v["v1"]["ns"]) / v["gce_ns"] for k, v in repeat.items()})
    smoke = STUDIES / "component-target-cutoff/evidence"
    completion, = [r for r in read(smoke / "decisions.json") if r["reference_cpu_ns"] is not None]
    ratios["watchdog/completion"] = Fraction(*completion["reference_cpu_ns"]) / read(smoke / "protocol.json")["spec"]["gce_median_ns"]
    ratios = {key: value * Fraction(39, 40) for key, value in ratios.items()}
    sort = read(STUDIES / "component-sort-holdout/results.json")["cases"]
    ratios.update({"sort/" + k: Fraction(*v["estimated_ns"]) / v["reference_ns"] for k, v in sort.items()})
    assert len(ratios) == 115
    return ratios


def replay():
    reg = read(HERE / "registration.json")
    assert packet.digest(raw(HERE / "registration.json")) == REGISTRATION_HASH
    for name, expected in read(EVIDENCE / "sha256.json").items():
        assert packet.digest((EVIDENCE / name).read_bytes()) == expected
    for filename in ("packet.py", "prepare.py", "targets.tar.gz"):
        assert packet.digest((HERE / filename).read_bytes()) == reg[filename.split(".")[0] + "_sha256"]
    cases = packet.read_packet(HERE)
    artifacts = packet.artifact_map(cases)
    assert packet.digest((json.dumps(artifacts, sort_keys=True) + "\n").encode()) == reg["artifacts_sha256"]
    for name, c in cases.items():
        assert packet.fingerprint(packet.execute_request(name, c, artifacts[name], limit_ms=reg["raw_watchdog_ms"])) == reg["cases"][name]["raw_request_sha256"]
    native = pinned(reg, cases, artifacts)
    samples, scales, nonces = cloud(reg, cases, artifacts)
    pricing = load("component-target-baseline/score.py")
    ratios = earlier_ratios()
    results = {}
    cutoff = Fraction(3, 10)
    for name, decision in zip(reg["case_order"], read(EVIDENCE / "cloud/block-decisions.json"), strict=True):
        assert decision["case"] == name and decision["instances"] == nonces and decision["clock"] == reg["clock"]
        ref = median(native[name])
        result = dict(status=decision["status"], gce_ns=ref, gce_range_ns=[min(native[name]), max(native[name])],
                      sdk_wall_ms=decision["elapsed_ns"]/1e6, within_30=False)
        results[name] = result
        assert decision["original_request_sha256"] == packet.fingerprint(packet.execute_request(name, cases[name], artifacts[name]))
        if decision["status"] == "Unavailable":
            assert decision["reference_cpu_ns"] is None
            continue
        assert decision["status"] == "Accepted" and decision["within_limit"] and decision["launches"] == 15 and decision["restarts"] == 0
        runs = {slot: [r["cpu_accounting"] for r in group] for slot, group in samples[name].items()}
        assert all(r["status"] == "Accepted" for group in samples[name].values() for r in group)
        predicted = pricing.fleet(runs, scales, target=True) * Fraction(*reg["factor"])
        assert predicted == Fraction(*decision["reference_cpu_ns"])
        raw_target = sorted(median(r["wait_target_ns"] for r in group) for group in runs.values())[1]
        ratio = predicted / ref
        result.update(estimate_ns=predicted.as_integer_ratio(), signed_error_pct=float(100*(ratio-1)),
                      raw_ns=raw_target, raw_error_pct=float(100*(Fraction(raw_target, ref)-1)), within_30=abs(ratio-1)<=cutoff)
        errors_by_reference = [predicted / t - 1 for t in native[name]]
        result["within_30_individual_references"] = sum(abs(e) <= cutoff for e in errors_by_reference)
        result["error_range_pct"] = [float(100 * f(errors_by_reference)) for f in (min, max)]
        ratios["named/" + name] = ratio
    errors = [abs(r["signed_error_pct"]) for r in results.values() if "signed_error_pct" in r]
    return dict(cases=results, within_30=sum(r["within_30"] for r in results.values()),
                median_absolute_pct=median(errors) if errors else None, worst_absolute_pct=max(errors, default=None),
                combined_count=len(ratios), combined_within_30=sum(abs(r-1)<=cutoff for r in ratios.values()),
                global_post_multiplier=load("component-native-holdout/sensitivity.py").feasible(ratios))


if __name__ == "__main__":
    print(json.dumps(replay(), indent=2, sort_keys=True, allow_nan=False))
