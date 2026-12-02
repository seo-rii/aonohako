"""Independently check captured component clock estimates without network access."""
from collections import defaultdict
from fractions import Fraction
from hashlib import sha256
import gzip
import json
from pathlib import Path
import re
from statistics import median


STUDY = Path(__file__).resolve().parent
ROOT = STUDY / "evidence/cloud"
CPU_KEYS = ("user_ns", "system_ns")
PRICE = Fraction(13_852_773, 9_344)
NATIVE_REFERENCE = "59509e48287d0eefed16f42d13f1fd24bac33166625876ae6d19d60cb369071b"
COMPONENT_REFERENCE = "04f032c5bfc667b4a39354afc127634d036326e9aafa0e90167eaadcc793b218"


def digest(raw):
    return sha256(raw).hexdigest()


def read(name):
    return json.loads((ROOT / name).read_bytes())


def nonnegative(value):
    return type(value) is int and value >= 0


def terminal_sse(text):
    frames = text.replace("\r\n", "\n").split("\n\n")
    messages = []
    for frame in frames:
        fields = frame.splitlines()
        if "event: result" in fields:
            messages.append(json.loads("\n".join(field[6:] for field in fields if field.startswith("data: "))))
    result, = messages
    return result


def verify_totals(rows, reference):
    data = json.loads(rows["response_body"])
    assert digest(rows["response_body"].encode()) == rows["response_sha256"]
    assert data["runtime_profile"] == "standard-v1" and data["thp_disabled"] == 1
    assert data["pypy_nursery_bytes"] == 4194304 and data["reference_sha256"] == NATIVE_REFERENCE
    totals, pairs = data["probes"], data["component_probes"]
    assert set(totals) == set(pairs) == set(reference) and len(reference) == 24
    ratios = defaultdict(list)
    for name, values in totals.items():
        measured = pairs[name]
        assert len(measured) == len(values) == 3
        for total, split in zip(values, measured, strict=True):
            assert all(nonnegative(split[key]) for key in CPU_KEYS)
            assert type(total) is int and total > 0 and sum(split[key] for key in CPU_KEYS) == total
        for key in CPU_KEYS:
            denominator = median(split[key] for split in measured)
            assert reference[name][key] > 0
            if denominator > 0:
                ratios[key].append(Fraction(reference[name][key], denominator))
    # All 24 controls keep their ranks. A zero observation leaves an
    # unbounded upper ratio, so the middle pair must fit the finite ranks.
    assert all(len(ratios[key]) >= 13 for key in CPU_KEYS)
    return {key: (sorted(ratios[key])[11] + sorted(ratios[key])[12]) / 2 for key in CPU_KEYS}


def verify_terminal(row, scale, expected, limit):
    assert row["output_matches_oracle"] is True
    assert row["stdin_sha256"] == digest(expected["input"])
    assert row["stdout_sha256"] == digest(expected["expected"])
    assert row["stdout_bytes"] == len(expected["expected"]) and row["raw_limit_ms"] == limit
    out = row["terminal"]
    assert out["status"] in ("Accepted", "Wrong Answer") and out["exit_code"] == 0
    assert out["verdict_source"] == "stdout" and out["cpu_time_ns"] > 0
    assert out["cpu_time_ns"] <= limit * 1_000_000
    audit = out["cpu_accounting"]
    fields = ("wait_user_ns", "wait_system_ns", "wait_minor_faults", "wait_max_rss_kb",
              "rusage_baseline_user_ns", "rusage_baseline_system_ns", "rusage_baseline_ns", "wait_target_ns")
    assert all(nonnegative(audit[name]) for name in fields) and audit["selected_source"] == "wait_rusage"
    user, system = audit["wait_user_ns"], audit["wait_system_ns"]
    pre_user, pre_system = audit["rusage_baseline_user_ns"], audit["rusage_baseline_system_ns"]
    baseline = audit["rusage_baseline_ns"]
    assert pre_user <= user and pre_system <= system and pre_user + pre_system == baseline
    assert user + system - baseline == audit["wait_target_ns"] == out["cpu_time_ns"]
    pages = min(Fraction(audit["wait_max_rss_kb"], 4), audit["wait_minor_faults"])
    raw_clock = scale["user_ns"] * user + max(Fraction(0), scale["system_ns"] * system - PRICE * pages)
    return raw_clock, out["status"]


def verify_compiler_reuse(reg, packet, cases, directory):
    plan = json.loads((directory / "confirmed-freeze.json").read_bytes())
    assert plan["commit"] == reg["compiler_freeze"] == "de9a41e3ccd97391ff58de5ab69e3dc9aa07b9b1"
    assert plan["registration_sha256"] == reg["compiler_registration_sha256"] == "b0ea17c5ca12b5bbd79c16cee0d5f7502e08d5c8e7cc79306153458b39edb44c"
    artifacts_raw = (directory / "artifacts.json").read_bytes()
    compiled_raw = (directory / "compiled.json").read_bytes()
    log_raw = (directory / "compile-http.jsonl").read_bytes()
    cleanup_raw = (directory / "independent-deletion.json").read_bytes()
    assert digest(artifacts_raw) == reg["compiler_artifacts_sha256"] == "8b2a7615230b2a55e853047ada1ac8ab9f2946bf7c8ee621209afb02e0ed434c"
    assert digest(compiled_raw) == reg["compiler_manifest_sha256"]
    assert digest(log_raw) == reg["compiler_http_sha256"]
    assert digest(cleanup_raw) == reg["compiler_cleanup_sha256"]
    compiled = json.loads(compiled_raw)
    assert compiled["artifacts_sha256"] == digest(artifacts_raw)
    artifacts = json.loads(artifacts_raw)
    assert set(artifacts) == set(compiled["cases"]) == set(cases)
    assert compiled["case_order"] == reg["case_order"] and compiled["slot"] == 0
    enrolled = json.loads((directory / "enrollment.json").read_bytes())
    removed = json.loads(cleanup_raw)
    old_instances = []
    for slot, (worker, cleanup) in enumerate(zip(enrolled, removed, strict=True)):
        assert slot == worker["slot"] == cleanup["slot"] and worker["freeze"] == plan["commit"]
        assert worker["service"] == cleanup["name"] and worker["uid"] == cleanup["uid"]
        assert cleanup["deleted_http"] == 404 and len(worker["revisions"]) == len(cleanup["revisions"]) == 1
        assert cleanup["revisions"][0] == dict(worker["revisions"][0], deleted_http=404)
        old_instances.append(worker["instance"])
    assert len(set(old_instances)) == 5 and compiled["instance"] == old_instances[0]

    rows = [json.loads(line) for line in log_raw.splitlines()]
    assert len(rows) == 96
    for i, name in enumerate(reg["case_order"]):
        receipt = compiled["cases"][name]
        left, event, right = rows[i*3 : i*3+3]
        assert [r["ordinal"] for r in (left, event, right)] == [3*i+1, 3*i+2, 3*i+3]
        assert all(r["slot"] == 0 and r["scenario"] == "compile/" + name for r in (left, event, right))
        for neighbor in (left, right):
            assert neighbor["path"] == "/internal/worker-instance" and neighbor["response_status"] == 204
            assert neighbor["response_instance"] == old_instances[0]
        assert receipt["discover_before_ordinal"] == left["ordinal"] and receipt["discover_after_ordinal"] == right["ordinal"]
        assert receipt["compile_http_ordinal"] == event["ordinal"] and receipt["instance"] == old_instances[0]
        assert event["path"] == "/compile" and event["response_status"] == 200
        assert event["expected_instance"] is None and event["response_instance"] is None
        expected = packet.fingerprint(packet.compile_request(cases[name]))
        assert event["canonical_request_sha256"] == receipt["compile_request_sha256"] == expected
        assert digest(event["response_body"].encode()) == event["response_sha256"]
        result = terminal_sse(event["response_body"])
        assert result["status"] == "OK" and result["artifacts"] == artifacts[name]
        assert receipt["files"] == packet.artifact_digests(cases[name], artifacts[name])
    return artifacts_raw, compiled_raw, old_instances


def replay():
    plan = read("confirmed-freeze.json")
    registration = STUDY / "registration.json"
    raw = registration.read_bytes()
    assert digest(raw) == plan["registration_sha256"]
    reg = json.loads(raw)
    assert digest((STUDY / "packet.py").read_bytes()) == reg["packet_sha256"]
    import packet

    cases = packet.read_packet(STUDY)
    reference_file = ROOT / "component_reference.json"
    raw = reference_file.read_bytes()
    assert digest(raw) == COMPONENT_REFERENCE
    reference = json.loads(raw)["medians"]

    compiler = None
    if "compiler_freeze" in reg:
        compiler_dir = ROOT.with_name("cloud-compiler-attempt")
        compiler = verify_compiler_reuse(reg, packet, cases, compiler_dir)
        for filename in ("artifacts.json", "compiled.json"):
            assert (ROOT / filename).read_bytes() == (compiler_dir / filename).read_bytes()

    compilation = read("compiled.json")
    raw_artifacts = (ROOT / "artifacts.json").read_bytes()
    assert digest(raw_artifacts) == compilation["artifacts_sha256"]
    assert compilation["case_order"] == reg["case_order"] and compilation["slot"] == 0
    artifacts = json.loads(raw_artifacts)
    assert set(artifacts) == set(compilation["cases"]) == set(cases)

    instances = []
    for slot, (meta, deleted) in enumerate(zip(read("enrollment.json"), read("independent-deletion.json"), strict=True)):
        assert meta["slot"] == deleted["slot"] == slot and meta["freeze"] == plan["commit"]
        assert meta["uid"] == deleted["uid"] and meta["service"] == deleted["name"]
        assert deleted["deleted_http"] == 404 and len(deleted["revisions"]) == len(meta["revisions"]) == 1
        assert deleted["revisions"][0] == dict(meta["revisions"][0], deleted_http=404)
        nonce = meta["instance"]
        assert re.fullmatch(r"[a-f0-9]{32}", nonce)
        instances.append(nonce)
    assert len(set(instances)) == 5
    if compiler is None:
        assert compilation["instance"] == instances[0]
    else:
        assert not set(instances) & set(compiler[2])

    received = defaultdict(list)
    checks = {}
    censored_probes = set()
    hashes = {}
    discovery = {}
    with gzip.open(ROOT / "http.jsonl.gz", "rt", encoding="utf-8") as source:
        for ordinal, line in enumerate(source, 1):
            row = json.loads(line)
            assert row["ordinal"] == ordinal and type(row["elapsed_ns"]) is int and row["elapsed_ns"] > 0
            path, slot = row["path"], row["slot"]
            if path == "/internal/worker-instance":
                assert row["response_instance"] == instances[slot]
                assert row["expected_instance"] is None and row["response_status"] == 204
                discovery[ordinal] = (row["scenario"], slot)
                continue
            assert row["response_status"] == 200
            if path != "/compile":
                assert row["expected_instance"] == row["response_instance"] == instances[slot]
            if path == "/internal/clock-probes":
                repeat = row["scenario"].startswith("diagnostic/native-watchdog/")
                boot_request = {"slot": slot, "runtime_profile": "standard-v1", "include_component_probes": True}
                assert row["canonical_request_sha256"] == packet.fingerprint(boot_request)
                actual = verify_totals(row, reference)
                if repeat:
                    assert slot in checks and slot not in censored_probes and actual == checks[slot]
                    censored_probes.add(slot)
                else:
                    assert slot not in checks
                    checks[slot] = actual
            elif path == "/compile":
                assert compiler is None
                name = row["scenario"].removeprefix("compile/")
                receipt = compilation["cases"][name]
                assert slot == 0 and receipt["compile_http_ordinal"] == ordinal and receipt["instance"] == instances[0]
                assert row["expected_instance"] is None and row["response_instance"] is None
                assert receipt["discover_before_ordinal"] == ordinal - 1
                assert receipt["discover_after_ordinal"] == ordinal + 1
                expected = packet.fingerprint(packet.compile_request(cases[name]))
                assert row["canonical_request_sha256"] == receipt["compile_request_sha256"] == expected
                assert digest(row["response_body"].encode()) == row["response_sha256"]
                result = terminal_sse(row["response_body"])
                assert result["status"] == "OK" and result["artifacts"] == artifacts[name]
                assert receipt["files"] == packet.artifact_digests(cases[name], artifacts[name]) and name not in hashes
                hashes[name] = row["response_sha256"]
            elif path == "/execute":
                received[row["scenario"]].append(row)
            else:
                raise ValueError("unexpected recorded endpoint")

    assert set(checks) == set(range(5))
    if compiler is None:
        assert set(hashes) == set(cases)
        for name, item in compilation["cases"].items():
            for key in ("discover_before_ordinal", "discover_after_ordinal"):
                assert discovery[item[key]] == ("compile/" + name, 0)
    else:
        assert not hashes
    decided = read("decisions.json")
    assert [o["case"] for o in decided] == reg["case_order"]
    assert read("counts.json") == {"compile": 0 if compiler else 32, "probe": 5, "execute": 480}
    optional = read("diagnostics.json") if reg.get("diagnostics") else []
    assert len(optional) == len(reg.get("diagnostics", ()))
    has_watchdog = any(spec["kind"] == "native-watchdog" for spec in reg.get("diagnostics", ()))
    assert censored_probes == (set(range(5)) if has_watchdog else set())
    for outcome in decided:
        assert outcome["scenario"] == "sdk/" + outcome["case"]
        assert outcome["limit_ms"] == reg["accepted_limit_ms"] and outcome["status"] == "Accepted"
    statuses = {"wrong-answer": "Wrong Answer", "completed-over-limit": "Time Limit Exceeded", "native-watchdog": "Unavailable"}
    for spec, outcome in zip(reg.get("diagnostics", ()), optional, strict=True):
        assert outcome["scenario"] == f"diagnostic/{spec['kind']}/{spec['case']}"
        assert outcome["case"] == spec["case"] and outcome["limit_ms"] == spec["threshold_ms"]
        assert outcome["status"] == statuses[spec["kind"]]
        if spec["kind"] == "native-watchdog":
            assert outcome["raw_watchdog_ms"] == spec["raw_watchdog_ms"]
    for outcome in [*decided, *optional]:
        scenario = outcome["scenario"]
        assert scenario in received
        rows = received.pop(scenario)
        name = outcome["case"]
        request = packet.execute_request(
            name, cases[name], artifacts[name], verdict=("Wrong Answer" if outcome["status"] == "Wrong Answer" else "Accepted"),
            limit_ms=outcome["limit_ms"],
        )
        watchdog = outcome.get("raw_watchdog_ms", reg["raw_watchdog_ms"])
        outgoing = dict(request, limits=dict(request["limits"], time_ms=watchdog))
        hash_expected = packet.fingerprint(outgoing)
        assert all(row["canonical_request_sha256"] == hash_expected for row in rows)
        if outcome["status"] == "Unavailable":
            assert outcome["reference_cpu_ns"] is None and len(rows) == 1
            row = rows[0]
            out = row["terminal"]
            assert row["slot"] == 0 and row["raw_limit_ms"] == watchdog
            assert out["status"] == "Time Limit Exceeded" and out["verdict_source"] == "cpu_time"
            assert out["cpu_time_ns"] > watchdog * 1_000_000
            continue
        values = defaultdict(list)
        assert [r["slot"] for r in rows] == [slot for slot in range(5) for _ in range(3)]
        expected_status = "Wrong Answer" if outcome["status"] == "Wrong Answer" else "Accepted"
        for row in rows:
            slot = row["slot"]
            estimate, source_status = verify_terminal(row, checks[slot], cases[name], watchdog)
            assert source_status == expected_status
            values[slot].append(estimate)
        second = sorted(median(v) for v in values.values())[1]
        in_time = second <= outcome["limit_ms"] * 1_000_000
        assert second == Fraction(*outcome["reference_cpu_ns"])
        assert outcome["launches"] == 15 and outcome["restarts"] == 0
        assert outcome["within_limit"] == in_time
        assert outcome["status"] == (expected_status if in_time else "Time Limit Exceeded")
    assert not received
    return {"complete": len(decided), "http_rows": ordinal, "diagnostics": [v["status"] for v in optional]}


if __name__ == "__main__":
    print(json.dumps(replay(), sort_keys=True))
