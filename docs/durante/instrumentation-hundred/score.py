"""Portable receipt replay; uses only frozen JSON/GZip artifacts and Python."""

import argparse
import gzip
import json
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path
from statistics import median


def h(x):
    return sha256(x).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def sse(body):
    results = []
    log = []
    for event in body.replace("\r\n", "\n").split("\n\n"):
        typ = []
        data = []
        for line in event.splitlines():
            if line.startswith("event:"):
                typ.append(line[6:].strip())
            if line.startswith("data:"):
                data.append(line[5:].lstrip(" "))
        if not typ:
            continue
        assert len(typ) == 1
        item = json.loads("\n".join(data))
        if typ[0] == "result":
            results.append(item)
        elif typ[0] == "log" and item.get("stream") == "stdout":
            log.append(item["chunk"])
    (t,) = results
    if "stdout" in t and log:
        assert t["stdout"] == "".join(log)
    return t, t.get("stdout", "".join(log)).encode()


FREEZES = {
    "original": "462a84294d809e436b3621f38c285bd3ad3121b7a3158d8c9d27957f03d6967b",
    "pre-enrollment": "1a372e5044d6396961d511071098c4344f337cafd9dc2447b93fe9c6752e387b",
    "managed": "a47aa211d588de39ce4346969bde091d58dd53666888b5c841ff3dc4dba018ec",
}
REQUESTS = "4ee0b45303e808e968935f0afc4fe14dbc37462ad28a26a7d4fc2d415877c086"


def check_protocol(folder, book):
    q = read(folder / "protocol.json")
    assert h((folder / "protocol.json").read_bytes()) == FREEZES[folder.name]
    assert q["request_manifest_sha256"] == REQUESTS
    assert q["source_commit"] == "149330a0fec3bd8afee3a39add94a05994ea39f9"
    assert q["budget"] == (1 << 63) - 1 and q["clock"] == "instructions_plus_movs_stos_bytes_v1"
    assert q["hard"] == dict(cpu_time_ms=120000, wall_time_ms=170000, memory_mb=1536)
    sequence = []
    for i, case in enumerate(book):
        if folder.name != "original" and case["language"] not in ("JAVASCRIPT", "ERLANG"):
            continue
        name = case["case_id"]
        plan = q["cases"][name]
        assert all(case[k] == plan[k] for k in case)
        assert case["request_sha256"] == plan["arms"]["native"]
        arms = ("native", "v13-live") if i % 2 == 0 else ("v13-live", "native")
        sequence.extend(dict(case=name, arm=arm) for arm in arms)
    assert sequence == q["schedule"] and len(sequence) == 2 * len(q["cases"])
    if folder.name != "original":
        assert q["parent_addendum"] == FREEZES["original"]
    return q


def replay(folder, q):
    meta = read(folder / "enrollment.json")
    inst = meta["instance"]
    install = meta["install"]
    assert q["aonohako_freeze"] == "115879101626a29fd169c99b821358312523fa35"
    assert h((folder / "protocol.json").read_bytes()) == meta["freeze"]
    assert meta["absent_before"] and meta["unauthenticated_status"] in (401, 403)
    assert (
        install["worker_nonce"] == inst
        and install["pinned_cpu"] == min(install["available_affinity"])
        and install["worker_affinity"] == [install["pinned_cpu"]]
    )
    assert (
        install["server_sha256"] == install["executable_sha256"] == q["provided_v13"]["files"]["server"]
        and install["runtime_sha256"] == q["pack_sha256"]
    )
    assert meta["settings"] == dict(
        cpu="1",
        memory="2Gi",
        gen2=True,
        boost=False,
        max_instances=1,
        concurrency=1,
        operator_profile="standard-v1",
    )
    (deleted,) = read(folder / "independent-deletion.json")
    assert (
        deleted["name"] == meta["service"]
        and deleted["uid"] == meta["uid"]
        and deleted["deleted_http"] == 404
    )
    assert len(meta["revisions"]) == 1 and deleted["revisions"] == [
        dict(meta["revisions"][0], deleted_http=404)
    ]
    lines = gzip.decompress((folder / "trials.jsonl.gz").read_bytes()).splitlines()
    assert len(lines) == len(q["schedule"])
    if folder.name == "managed":
        assert (
            install["managed_sha256"] == q["managed_sha256"]
            and install["managed_executables_sha256"] == q["managed_files"]
        )
        assert q["managed_sha256"] == "42fd43f4f2370c208ef4d664401b8ba763b1f166a091b7b38c7b0e2c2ac68873"
    by_case = defaultdict(dict)
    for n, (line, design) in enumerate(zip(lines, q["schedule"], strict=True), 1):
        row = json.loads(line)
        name, arm = design["case"], design["arm"]
        c = q["cases"][name]
        family = q["families"][c["language"]]
        assert name == row["case"] and arm == row["arm"] and row["ordinal"] == n and arm not in by_case[name]
        assert row["request_sha256"] == c["arms"][arm] and row["expected_nonce"] == inst
        r = dict(language=c["language"], qualified=False)
        by_case[name][arm] = r
        if row.get("transport_error"):
            r["reason"] = "transport " + row["transport_error"]
            continue
        assert h(row["response_body"].encode()) == row["response_sha256"]
        assert row["caller_ns"] > 0 and 0 <= row["backend_ns"] <= row["caller_ns"]
        if row["response_nonce"] != inst or row["post_nonce"] != inst:
            r["reason"] = "worker identity changed"
            continue
        if row["http"] != 200:
            r["reason"] = "HTTP " + str(row["http"]) + " " + row["response_body"][:300]
            continue
        t, out = sse(row["response_body"])
        correct = h(out) == c["expected_sha256"] and not t.get("stdout_truncated", False)
        audit = t.get("cpu_accounting", {})
        m = t.get("work_measurement", {})
        e = t.get("work_measurement_execution", {})
        r.update(
            status=t["status"],
            reason=t.get("reason", ""),
            verdict_source=t.get("verdict_source"),
            stdout_matches=correct,
            exit_code=t.get("exit_code"),
            wall_ns=t.get("wall_time_ms", 0) * 1000000,
            cpu_ns=t.get("cpu_time_ns", 0),
            backend_ns=row["backend_ns"],
            https_ns=row["caller_ns"],
        )
        clock = e.get("clock", {})
        rep = m.get("rep_breakdown", {})
        binding = m.get("installation", {})
        if arm == "native":
            good = t["status"] == "Accepted" and t.get("verdict_source") == "stdout" and not m and not e
        else:
            counters = {
                key: m.get(key)
                for key in (
                    "instructions",
                    "rep_bytes",
                    "family",
                    "quality",
                    "images",
                    "processes",
                    "signals_observed",
                    "integrity_verified",
                )
            }
            counters.update(
                movs_bytes=rep.get("movs_bytes"),
                stos_bytes=rep.get("stos_bytes"),
                live_progress=clock.get("progress"),
            )
            r.update(
                measurement=counters,
                execution_state=e.get("state"),
                termination_source=e.get("termination_source"),
            )
            live = (
                clock.get("metric") == q["clock"]
                and clock.get("state") == "observed"
                and clock.get("budget") == q["budget"]
            )
            expected_progress = dict(
                instructions=m.get("instructions"),
                movs_bytes=rep.get("movs_bytes"),
                stos_bytes=rep.get("stos_bytes"),
            )
            manifest = q["provided_v13"]
            installed = (
                binding.get("source_commit") == manifest["upstream"]
                and binding.get("unchanged_before_after")
                and all(
                    binding.get(k) == manifest["files"][f]
                    for k, f in [
                        ("client_sha256", "lib/libdurante.so"),
                        ("launcher_sha256", "dynamorio/bin64/drrun"),
                        ("release_core_sha256", "dynamorio/lib64/release/libdynamorio.so"),
                    ]
                )
            )
            good = (
                t.get("verdict_source") == "durante_complete"
                and e.get("state") == "complete"
                and e.get("output_matches")
                and e.get("termination_source") == "stdout"
                and e.get("raw_limits") == q["hard"]
                and m.get("complete")
                and m.get("authority") == "diagnostic_only"
                and m.get("family") == family
                and m.get("cpuid_profile") == "x86-64-v2"
                and m.get("engine_profile") == manifest["engine"]
                and installed
                and (m.get("instructions") or 0) > 0
                and live
                and clock.get("progress") == expected_progress
            )
            r["live_matches_final"] = bool(live and clock.get("progress") == expected_progress)
        cpu = audit.get("selected_source") == "wait_rusage" and audit.get("wait_target_ns") == r["cpu_ns"] > 0
        r["qualified"] = bool(good and cpu and correct and r["exit_code"] == 0)

    def group(names):
        pairs = [k for k in names if all(by_case[k][a]["qualified"] for a in ("native", "v13-live"))]
        result = dict(
            count=len(names),
            ordinary_correct=sum(by_case[k]["native"]["qualified"] for k in names),
            instrumented_complete=sum(by_case[k]["v13-live"]["qualified"] for k in names),
            complete_pairs=len(pairs),
        )
        for key in ("wall_ns", "cpu_ns", "backend_ns", "https_ns"):
            ratios = [
                by_case[k]["v13-live"][key] / by_case[k]["native"][key]
                for k in pairs
                if by_case[k]["native"][key] > 0
            ]
            if ratios:
                result[key + "_ratio"] = {
                    "count": len(ratios),
                    "min": min(ratios),
                    "median": median(ratios),
                    "max": max(ratios),
                }
        failures = Counter(
            by_case[k]["v13-live"].get("reason", "incomplete receipt")[:250]
            for k in names
            if not by_case[k]["v13-live"]["qualified"]
        )
        result["instrumented_failure_reasons"] = dict(failures)
        return result

    assert set(by_case) == set(q["cases"]) and all(set(a) == {"native", "v13-live"} for a in by_case.values())
    return dict(
        total=group(by_case),
        by_language={
            lang: group([k for k, c in q["cases"].items() if c["language"] == lang])
            for lang in sorted({c["language"] for c in q["cases"].values()})
        },
        cases=dict(by_case),
        worker_cpu=install["cpu_model"],
        cleanup=dict(services=1, revisions=1),
    )


def check_wire(directory, protocol):
    """Bind every instrumented request to the same ordinary executable/input bytes."""
    import base64

    for name, case in protocol["cases"].items():
        wire = gzip.decompress((directory / (name + ".json.gz")).read_bytes())
        assert h(wire) == case["request_sha256"] == case["arms"]["native"]
        request = json.loads(wire)
        assert request["lang"] == case["language"] and request["entry_point"] == case["entry_point"]
        assert h(request["stdin"].encode()) == case["input_sha256"]
        assert h(request["expected_stdout"].encode()) == case["expected_sha256"]
        assert {
            b["name"]: h(base64.b64decode(b["data_b64"], validate=True)) for b in request["binaries"]
        } == case["artifact_digests"]
        metered = dict(
            request,
            work_measurement=True,
            work_measurement_limits={k: protocol["hard"][k] for k in ("cpu_time_ms", "wall_time_ms", "memory_mb")},
            work_measurement_clock={"version": 1, "budget": protocol["budget"]},
        )
        encoded = json.dumps(metered, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
        assert h(encoded) == case["arms"]["v13-live"]


def score(directory, external_manifest, request_data=None):
    assert h(external_manifest.read_bytes()) == REQUESTS
    book = read(external_manifest)["cases"]
    assert len(book) == len({r["input_sha256"] for r in book}) == 100
    protocols = {group: check_protocol(directory / group, book) for group in FREEZES}
    if request_data is not None:
        for group in ("original", "managed"):
            check_wire(request_data, protocols[group])
    attempt = directory / "pre-enrollment"
    slot = read(attempt / "slot-0.json")
    (deleted,) = read(attempt / "independent-deletion.json")
    error = read(attempt / "exception.json")
    assert slot["uid"] == deleted["uid"] and deleted["deleted_http"] == 404
    assert slot["revisions"] and deleted["revisions"] == [
        dict(rev, deleted_http=404) for rev in slot["revisions"]
    ]
    assert (
        error["collector_exit"]
        and error["measured_requests"] == 0
        and error["stage"] == "worker identity before enrollment"
    )
    assert protocols["pre-enrollment"]["schedule"] == protocols["managed"]["schedule"]
    assert protocols["pre-enrollment"]["cases"] == protocols["managed"]["cases"]
    results = {group: replay(directory / group, protocols[group]) for group in ("original", "managed")}
    return dict(cohorts=results, enrollment_failure=error, cleanup={"services": 3, "revisions": 3})


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run this evidence verifier with assertions enabled")
    here = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--request-manifest", type=Path, default=here.parent / "component-corpus100/request-manifest.json"
    )
    parser.add_argument(
        "--request-data",
        type=Path,
        help="verify the SHA-256 of both wire bodies using the reproduced ordinary requests",
    )
    options = parser.parse_args()
    for key, expected in read(here / "evidence-sha256.json").items():
        assert h((here / key).read_bytes()) == expected
    print(json.dumps(score(here, options.request_manifest, options.request_data), indent=2, sort_keys=True))
