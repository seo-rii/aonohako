"""Replay ordinary and live Durante v13 executions on two single-worker Cloud Run cohorts."""

import gzip
import json
import sys
from collections import Counter, defaultdict
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
NAMED = HERE.parent / "component-named-native"
sys.path.insert(0, str(NAMED))
sys.path.insert(0, str(HERE.parents[2] / "python"))
import packet
from aonohako.http_fleet import _terminal

ARMS = ("native", "v13-live")
METRICS = ("wall", "cpu", "execute", "https")


def digest(data):
    return sha256(data).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def verify_named_requests(protocol):
    assert digest((NAMED / "registration.json").read_bytes()) == protocol["registration_sha256"]
    cases = packet.read_packet(NAMED)
    binaries = packet.artifact_map(cases)
    assert set(cases) == set(protocol["cases"])
    for name, c in cases.items():
        profile = protocol["cases"][name]
        assert profile["binary_sha256"] == digest(c["binary"])
        assert profile["stdin_sha256"] == digest(c["input"]) and profile["stdout_sha256"] == digest(c["expected"])
        native = packet.execute_request(name, c, binaries[name])
        native["limits"] = protocol["nominal"]
        metered = dict(native, work_measurement=True, work_measurement_limits=protocol["hard"],
                       work_measurement_clock={"version": 1, "budget": protocol["budget"]})
        for arm, request in zip(ARMS, (native, metered), strict=True):
            wire = json.dumps(request, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
            assert profile["arms"][arm] == dict(sha256=digest(wire), wire_bytes=len(wire))


def verify_meter(result, family, protocol):
    m = result["work_measurement"]
    e = result["work_measurement_execution"]
    assert result["status"] == "Container Initialization Failed" and result["verdict_source"] == "durante_complete"
    assert m["authority"] == "diagnostic_only" and m["complete"] and m["quality"] == "uninterrupted"
    assert m["integrity_verified"] is False
    assert m["family"] == family and m["images"] == m["processes"] == 1
    assert e["state"] == "complete" and e["termination_source"] == "stdout" and e["output_matches"]
    assert e["nominal_limits"] == protocol["nominal"] and e["raw_limits"] == protocol["hard"]
    manifest = protocol["provided_v13"]
    assert m["cpuid_profile"] == "x86-64-v2" and m["engine_profile"] == manifest["engine"]
    assert m["signals_observed"] == m["unsupported_rep_entries"] == 0
    assert "latency_bound" not in m and "memory_operand_bytes" not in m
    binding = m["installation"]
    assert binding["unchanged_before_after"] and binding["source_commit"] == manifest["upstream"]
    for key, filename in (("client_sha256", "lib/libdurante.so"), ("launcher_sha256", "dynamorio/bin64/drrun"),
                          ("release_core_sha256", "dynamorio/lib64/release/libdynamorio.so")):
        assert binding[key] == manifest["files"][filename]
    clock = e["clock"]
    rc = m["rep_breakdown"]
    assert m["instructions"] > 0 and m["rep_bytes"] == rc["movs_bytes"] + rc["stos_bytes"]
    assert clock["state"] == "observed" and clock["metric"] == protocol["clock"] and clock["budget"] == protocol["budget"]
    assert clock["progress"] == dict(instructions=m["instructions"], movs_bytes=rc["movs_bytes"], stos_bytes=rc["stos_bytes"])


def read_samples(folder, file, schedule, q, instance):
    times = defaultdict(list)
    observed = Counter()
    rows = gzip.decompress((folder / file).read_bytes()).splitlines()
    for ordinal, (line, design) in enumerate(zip(rows, schedule, strict=True), 1):
        row = json.loads(line)
        name, arm = design["case"], design["arm"]
        case = q["cases"][name]
        assert row["ordinal"] == ordinal and all(row[key] == value for key, value in design.items())
        assert row["backend_nonce"] == row["post_nonce"] == row["response_nonce"] == instance
        body = row["response_body"].encode()
        assert row["http"] == 200 and row["response_sha256"] == digest(body)
        assert row["request_sha256"] == case["arms"][arm]["sha256"]
        result = _terminal(BytesIO(body))
        assert row["status"] == result["status"] and row["reason"] == result.get("reason")
        stdout = result["stdout"].encode()
        assert digest(stdout) == row["output_sha256"] == case["stdout_sha256"] and len(stdout) == case["stdout_bytes"]
        assert result["exit_code"] == 0 and not result.get("stdout_truncated") and not result.get("stderr_truncated")
        assert not result.get("cpu_time_sampling") and not result.get("cpu_time_normalization")
        audit = result["cpu_accounting"]
        assert audit["selected_source"] == "wait_rusage"
        assert 0 < audit["wait_target_ns"] == result["cpu_time_ns"] == row["cpu_ns"]
        assert result["wall_time_ms"] == row["wall_ms"] >= 0 and row["caller_elapsed_ns"] >= row["proxy_elapsed_ns"] > 0
        if arm == "native":
            assert result["status"] == "Accepted" and result["verdict_source"] == "stdout"
            assert not any(k.startswith("work_measurement") for k in result)
        else:
            assert arm == "v13-live"
            verify_meter(result, "cpp" if case["lang"] == "CPP20" else "native", q)
        times[name, arm].append(dict(wall=row["wall_ms"] * 1_000_000, cpu=row["cpu_ns"],
                                     execute=row["proxy_elapsed_ns"], https=row["caller_elapsed_ns"]))
        observed[name, arm, row["rep"]] += 1
    return times, observed


def replay(cohort, pairs, freeze):
    folder = HERE / cohort
    q = read(folder / "protocol.json")
    meta = read(folder / "enrollment.json")
    assert digest((folder / "protocol.json").read_bytes()) == meta["freeze"] == freeze
    assert q["dispatch"] == "default" and not q["latency_bound"] and not q["operand_bytes"]
    assert q["clock"] == "instructions_plus_movs_stos_bytes_v1" and q["budget"] == (1 << 63) - 1
    assert meta["absent_before"] and meta["unauthenticated_status"] in (401, 403)
    deleted, = read(folder / "independent-deletion.json")
    assert deleted["name"] == meta["service"] and deleted["uid"] == meta["uid"] and deleted["deleted_http"] == 404
    assert len(meta["revisions"]) == 1 and deleted["revisions"] == [dict(meta["revisions"][0], deleted_http=404)]
    install = meta["install"]
    settings = meta["settings"]
    assert settings["gen2"] and settings["cpu"] == "1" and settings["memory"] == "2Gi"
    assert settings["operator_profile"] == "standard-v1" and settings["boost"] is False
    assert install["revision"] == meta["revisions"][0]["name"].rsplit("/", 1)[-1]
    assert settings["concurrency"] == settings["max_instances"] == 1
    assert install["worker_affinity"] == [install["pinned_cpu"]] and install["worker_nonce"] == meta["instance"]
    assert install["server_sha256"] == install["executable_sha256"] == q["provided_v13"]["files"]["server"]
    assert install["runtime_sha256"] == q["pack_sha256"] and install["clock_budget"] == q["budget"]
    if cohort == "named":
        verify_named_requests(q)
        _, warmups = read_samples(folder, "warmups.jsonl.gz", q["warmups"], q, meta["instance"])
        assert warmups == Counter((name, arm, -1) for name in q["cases"] for arm in ARMS)
        for i in range(0, len(q["schedule"]), 2):
            first, second = q["schedule"][i:i + 2]
            assert (first["case"], first["rep"]) == (second["case"], second["rep"]) and first["arm"] != second["arm"]
        assert q["pairs"] == pairs
    times, actual = read_samples(folder, "trials.jsonl.gz", q["schedule"], q, meta["instance"])
    assert actual == Counter((name, arm, rep) for name in q["cases"] for arm in ARMS for rep in range(pairs))
    output = {}
    for name in sorted(q["cases"]):
        med = {arm: {metric: median(r[metric] for r in times[name, arm]) / 1_000_000 for metric in METRICS} for arm in ARMS}
        output[name] = dict(ms=med, ratio={k: med["v13-live"][k] / med["native"][k] for k in METRICS})
    return dict(cases=output, pairs_per_case=pairs, measured=len(q["schedule"]),
                warmups=len(q.get("warmups", [])), worker_cpu=install["cpu_model"],
                median_case_ratio={k: median(row["ratio"][k] for row in output.values()) for k in METRICS})


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("replay requires Python runtime assertions")
    for name, expected in read(HERE / "evidence-sha256.json").items():
        assert digest((HERE / name).read_bytes()) == expected
    print(json.dumps({name: replay(name, pairs, freeze) for name, pairs, freeze in (
        ("algorithms", 3, "6b7f6de82db2a561371444cd006b3c5809c53f3c9de7d9a1e7598fae95a0ab2c"), ("named", 6, "f33983092692fe455193f1f22de43888d5b4b9d1b851ebbdb28add02805355f9"),
    )}, indent=2, sort_keys=True, allow_nan=False))
