"""Verify original product traffic and score the two registered native references."""

import argparse
from collections import defaultdict
from fractions import Fraction
import gzip
from hashlib import sha256
import json
from pathlib import Path
from statistics import median

import packet

HERE = Path(__file__).resolve().parent
ORIGINAL = "0dfe574e1e8f3d654094897b1c091a08babae5fd"
FOLLOW = "cee31532443f054f0f71d0cbff5e9ebdba1df13d"
REG = "27aa86e0b343b523ecb457d54b9757658b8cc7b2eb23dae17be1c3ffea965e53"
SHARED = "c28895b724269442ebbe93474fbeac45e535ecc432e41f29b64a31f7e3d790ba"


def read(p):
    return json.loads(p.read_bytes())


def check(ok, detail):
    if not ok:
        raise ValueError(detail)


def digest(data):
    return sha256(data).hexdigest()


def terminal(raw):
    """Collect both native SSE log streams, retaining any terminal stream supplied."""
    streams = {"stdout": [], "stderr": []}
    result = None
    for event in raw.replace("\r\n", "\n").split("\n\n"):
        if not event.strip():
            continue
        check(result is None, "data after terminal result")
        fields = event.splitlines()
        kind = next((s[7:] for s in fields if s.startswith("event: ")), "")
        if kind not in ("log", "result"):
            continue
        data = json.loads("\n".join(s[6:] for s in fields if s.startswith("data: ")))
        if kind == "result":
            result = data
        elif data.get("stream") in streams:
            streams[data["stream"]].append(data["chunk"])
    check(isinstance(result, dict), "missing native terminal result")
    for name, chunks in streams.items():
        result.setdefault(name, "".join(chunks))
    return result


def native(result, answer, status):
    check(result["status"] == status, "unexpected native status")
    if status == "Time Limit Exceeded":
        check(
            result["verdict_source"] == "cpu_time" and result["reason"] == "cpu time limit exceeded",
            "ambiguous timeout",
        )
    else:
        check(
            result["verdict_source"] == "stdout"
            and type(result["exit_code"]) is int
            and result["exit_code"] == 0
            and result["stdout"] == answer,
            "incorrect process completion",
        )
    cpu = result["cpu_time_ns"]
    audit = result["cpu_accounting"]
    check(
        type(cpu) is int
        and cpu > 0
        and audit["selected_source"] == "wait_rusage"
        and type(audit["wait_target_ns"]) is int
        and audit["wait_target_ns"] == cpu,
        "unexpected native CPU accounting",
    )
    components = [audit[k] for k in ("wait_user_ns", "wait_system_ns", "rusage_baseline_ns")]
    check(
        all(type(value) is int and value >= 0 for value in components)
        and cpu == components[0] + components[1] - components[2],
        "wait-rusage components disagree with the charged CPU",
    )
    return cpu


def diagnosis(result, reg, standard):
    native(result, "42\n", "Accepted")
    info = json.loads(
        next(s.split("=", 1)[1] for s in result["stderr"].splitlines() if s.startswith("AONO_STANDARD_ID="))
    )
    check(
        info["executable_sha256"] == reg["pypy_sha256"]
        and info["version"] == reg["pypy_version"]
        and "isolated=1" in info["flags"]
        and "no_site=1" in info["flags"],
        "different PyPy or native launcher",
    )
    check(
        info["thp_disabled"] == (1 if standard else 0) and info["nursery_bytes"] > 0,
        "incorrect target page setting",
    )
    if standard:
        check(info["nursery_bytes"] == 4194304 and info["nursery_env"] == "4M", "target nursery differs")
    else:
        check(info["nursery_env"] is None, "ordinary process received an override")
    return info


def request_match(row, body):
    canonical = packet.fingerprint(body)
    wire = json.dumps(body, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
    check(
        row["canonical_request_sha256"] == canonical and row["request_sha256"] == digest(wire),
        "different HTTP request body",
    )
    return canonical


def gce(folder, reg, cases, shared=None):
    ident = read(folder / "identity.json")
    kernel = ident["kernel"]
    check(
        kernel["affinity"] == [1]
        and kernel["thread_siblings"] == "1"
        and kernel["cpu_models"] == ["AMD EPYC 7B13"]
        and ident["registration_sha256"] == REG
        and ident["worker_source"] == reg["server_commit"]
        and ident["worker_sha256"] == reg["server_sha256"]
        and ident["builder_sha256"] == reg["packet_sha256"]
        and ident["targets_sha256"] == reg["targets_sha256"],
        "wrong pinned GCE or software",
    )
    workers = ident["workers"]
    check(
        set(workers) == {"ordinary", "standard"}
        and len({w["nonce"] for w in workers.values()}) == 2
        and all(w["wrong_nonce_http"] == 412 and w["unique_thread_masks"] == [[1]] for w in workers.values()),
        "unbound GCE endpoints",
    )
    arts = {}
    if shared is None:
        compiled = read(folder / "compiles.json")
        for row in compiled:
            mode, key = row["mode"], row["case"]
            check(
                row["compile_request_sha256"] == packet.fingerprint(packet.compile_request(cases[key]))
                and row["artifact_sha256"] == packet.artifact_digests(cases[key], row["artifacts"])
                and row["worker_nonce"] == workers[mode]["nonce"],
                "unmatched GCE compilation",
            )
            arts[mode, key] = row["artifacts"]
        check(len(compiled) == len(arts) == 6, "incomplete GCE compilation")
    else:
        arts = {(m, k): v for m in workers for k, v in shared.items()}
    audit = read(folder / "audit.json")
    check(
        audit["cleanup"] == {"disks": 404, "instances": 404}
        and audit["rows"] == 28
        and audit["diagnostics"] == 4
        and audit["freeze"] == ORIGINAL
        and audit["registration_sha256"] == REG
        and audit["server_sha256"] == reg["server_sha256"],
        "GCE independent native trial and deletion audit differs",
    )
    for name, expected in audit["sha256"].items():
        check(Path(name).name == name, "unsafe audit member")
        data = (
            gzip.decompress((folder / (name + ".gz")).read_bytes())
            if name == "trials.jsonl"
            else (folder / name).read_bytes()
        )
        check(digest(data) == expected, "GCE audit member changed")
    if shared is not None:
        check(
            audit["same_vm"]
            and audit["append_only"]
            and audit["followup_commit"] == FOLLOW
            and audit["primary_audit_sha256"] == digest((folder.parent / "audit.json").read_bytes())
            and audit["source_artifacts_sha256"] == read(HERE / "compile-once.json")["artifact_sha256"],
            "GCE shared bundle differs",
        )
    ids = set()
    for obs in read(folder / "diagnostics.json"):
        mode, rep = obs["mode"], obs["rep"]
        check(
            obs["worker_nonce"] == workers[mode]["nonce"]
            and obs["actual"] == diagnosis(obs["native"], reg, mode == "standard"),
            "GCE diagnostic identity",
        )
        ids.add((mode, rep))
    check(ids == {(m, r) for m in workers for r in ("before", "after")}, "incomplete GCE diagnostics")
    raw = gzip.decompress((folder / "trials.jsonl.gz").read_bytes())
    samples = defaultdict(list)
    schedule = []
    modes = reg["gce"]["policies"]
    targets = reg["gce"]["cases"]
    for rep in range(1, reg["gce"]["rounds"] + 1):
        for index, key in enumerate(targets if rep % 2 else reversed(targets)):
            mode_order = modes if (rep + index) % 2 else reversed(modes)
            schedule.extend((mode, key, rep) for mode in mode_order)
    for num, (line, planned) in enumerate(zip(raw.splitlines(), schedule, strict=True), 1):
        r = json.loads(line)
        mode, key, rep = r["mode"], r["case"], r["rep"]
        case = cases[key]
        h = packet.fingerprint(packet.execute_request(key, case, arts[mode, key]))
        check(
            r["ordinal"] == num
            and r["boot_id"] == ident["boot_id"]
            and r["worker_nonce"] == workers[mode]["nonce"]
            and r["request_sha256"] == h
            and r["registration_sha256"] == REG
            and r["worker_sha256"] == reg["server_sha256"]
            and r["worker_source"] == reg["server_commit"],
            "GCE request or worker differs",
        )
        check(
            all(
                r[f] == reg["cases"][key][p]
                for f, p in (
                    ("input_sha256", "input_sha256"),
                    ("program_sha256", "program_sha256"),
                    ("stdout_sha256", "expected_sha256"),
                )
            ),
            "wrong GCE contents",
        )
        check((mode, key, rep) == planned, "wrong pinned reference schedule")
        samples[mode, key].append(native(r["native"], case["expected"].decode(), "Accepted"))
    check(len(schedule) == 28, "incomplete GCE trial")
    return ident, {
        (m, k): (packet.fingerprint(packet.execute_request(k, cases[k], arts[m, k])), median(v))
        for (m, k), v in samples.items()
    }


def cloud(folder, reg, cases, shared, ref, freeze):
    enrollment = read(folder / "enrollment.json")
    cleanup = read(folder / "cleanup.json")
    secondary = read(folder / "independent-deletion.json")
    check(len(enrollment) == len(cleanup) == len(secondary) == 5, "incomplete fleet")
    instances = [r["instance"] for r in enrollment]
    check(len(set(instances)) == 5, "repeated worker")
    models = []
    for i, (r, c, d) in enumerate(zip(enrollment, cleanup, secondary, strict=True)):
        inst = r["install"]
        check(
            r["slot"] == c["slot"] == d["slot"] == i
            and r["freeze"] == freeze
            and r["absent_before"]
            and r["unauthenticated_status"] in (401, 403)
            and inst["pinned_cpu"] == min(inst["available_affinity"]),
            "different enrollment",
        )
        check(
            inst["server_sha256"] == reg["server_sha256"]
            and inst["runtime_sha256"] == reg["runtime_bundle_sha256"]
            and inst["panel_sha256"] == reg["calibration_panel_sha256"]
            and r["settings"]
            == dict(
                cpu="1",
                memory="2Gi",
                boost=False,
                gen2=True,
                concurrency=1,
                max_instances=1,
                operator_profile="standard-v1",
            ),
            "different product worker",
        )
        (rev,) = c["revisions"]
        check(
            r["uid"] == c["uid"] == d["service_uid"]
            and r["service"] == c["name"] == d["service"] == inst["service"]
            and rev["uid"] == d["revision_uid"] == r["revisions"][0]["uid"]
            and rev["name"] == d["revision"]
            and rev["name"].endswith("/" + inst["revision"])
            and c["deleted_http"] == rev["deleted_http"] == d["revision_http"] == d["service_http"] == 404,
            "service or revision removal differs",
        )
        models.append(inst["cpu_model"])
    raw = gzip.decompress((folder / "http.jsonl.gz").read_bytes())
    events = list(map(json.loads, raw.splitlines()))
    arts = {(i, k): v for i in range(5) for k, v in (shared or {}).items()}
    prices, diags, recorded_fixed = {}, {}, []
    fixed, sdk = defaultdict(list), defaultdict(list)
    for num, r in enumerate(events, 1):
        i, path, scenario = r["slot"], r["path"], r["scenario"]
        check(r["ordinal"] == num and 0 <= i < 5 and r["elapsed_ns"] > 0, "wrong HTTP sequence")
        if path == "/internal/worker-instance":
            check(
                r["response_status"] == 204 and r["response_instance"] == instances[i],
                "wrong identity response",
            )
            continue
        check(r["response_status"] == 200, "failed HTTP operation")
        if path == "/compile":
            key = scenario.removeprefix("compile/")
            check(shared is None, "unexpected compile in shared cohort")
            request_match(r, packet.compile_request(cases[key]))
            res = terminal(r["response_body"])
            check(res["status"] == "OK" and (i, key) not in arts, "incorrect compilation")
            packet.artifact_digests(cases[key], res["artifacts"])
            arts[i, key] = res["artifacts"]
            continue
        check(
            r["expected_instance"] == r["response_instance"] == instances[i], "unbound successful operation"
        )
        if path == "/internal/clock-probes":
            request_match(r, dict(slot=i, runtime_profile=reg["profile"]))
            p = json.loads(r["response_body"])
            check(
                i not in prices
                and p["reference_sha256"] == ref["source"]["receipt_sha256"]
                and p["runtime_profile"] == reg["profile"]
                and p["thp_disabled"] == 1
                and p["pypy_nursery_bytes"] == 4194304
                and set(p["probes"]) == set(ref["control_keys"]),
                "wrong standardized calibration",
            )
            ratios = []
            for key, v in zip(ref["control_keys"], ref["reference"], strict=True):
                samples = p["probes"][key]
                check(
                    len(samples) == 3 and all(type(n) is int and n > 0 for n in samples),
                    "bad calibration sample",
                )
                ratios.append(Fraction(median(v), median(samples)))
            prices[i] = median(ratios)
            continue
        check(path == "/execute", "unknown product endpoint")
        result = terminal(r["response_body"])
        if scenario == "diagnostic":
            k = "diagnostic"
            request_match(r, packet.execute_request(k, cases[k], arts[i, k]))
            diags[i] = diagnosis(result, reg, True)
            continue
        kind, key, suffix = scenario.split("/")
        limit = r["raw_limit_ms"]
        expected = "Accepted" if kind == "fixed" else suffix
        body = packet.execute_request(key, cases[key], arts[i, key], verdict=expected, limit_ms=limit)
        h = request_match(r, body)
        cpu = native(result, cases[key]["expected"].decode(), result["status"])
        if result["status"] == "Time Limit Exceeded":
            check(cpu > limit * 1000000, "uncertified native CPU timeout")
        else:
            check(
                cpu <= limit * 1000000 and result["status"] == expected,
                "completed native status or cutoff differs",
            )
        if kind == "fixed":
            check(limit == 5000 and result["status"] == "Accepted", "ineligible fixed CPU observation")
            fixed[key, i].append((int(suffix), cpu, h, r["elapsed_ns"]))
            recorded_fixed.append(
                dict(slot=i, case=key, rep=int(suffix), cpu_ns=cpu, body_sha256=h, ordinal=num)
            )
        else:
            check(kind == "sdk", "unknown scenario")
            sdk[key, expected].append((i, cpu, limit, result["status"]))
    check(
        set(prices) == set(diags) == set(range(5)) and len(arts) == 15,
        "missing worker, compilation or diagnostic",
    )
    check(read(folder / "fixed.json") == recorded_fixed, "stored fixed samples differ from raw HTTP")
    check(
        read(folder / "compiled.json")
        == {str(i): {k: packet.artifact_digests(v, arts[i, k]) for k, v in cases.items()} for i in range(5)},
        "stored artifact hashes differ",
    )
    if shared is None:
        external = read(folder / "verified-diagnostics.json")
        check(
            set(external) == {str(i) for i in range(5)}
            and all(external[str(i)]["identity"] == d for i, d in diags.items()),
            "recovered SSE stderr diagnostics differ",
        )
    exact = {}
    for key in reg["numeric_cases"]:
        raw_medians, latencies, hashes = [], [], set()
        for slot in range(5):
            runs = fixed[key, slot]
            check(len(runs) == 3 and sorted(v[0] for v in runs) == [0, 1, 2], "missing fixed repeat")
            raw_medians.append(median(v[1] for v in runs))
            hashes.update(v[2] for v in runs)
            latencies.append(median(v[3] for v in runs))
        estimate = sorted(prices[i] * t for i, t in enumerate(raw_medians))[1]
        exact[key] = dict(
            estimate=estimate,
            body_hashes=sorted(hashes),
            raw_worker_medians_ns=raw_medians,
            request_elapsed_medians_ns=latencies,
        )
    decisions = read(folder / "decisions.json")
    check(len(decisions) == 4, "missing SDK scenario")
    for d, (key, expected, limit) in zip(decisions, reg["sdk_cases"], strict=True):
        check(
            d["case"] == key and d["expected"] == expected and d["limit_ms"] == limit and d["elapsed_ns"] > 0,
            "wrong SDK scenario",
        )
        runs = sdk[key, expected]
        if d["status"] == "Unavailable":
            check(
                shared is None and len({packet.fingerprint(arts[i, key]) for i in range(5)}) > 1 and not runs,
                "unavailable result lacks the registered artifact mismatch",
            )
            continue
        common_request = packet.execute_request(
            key, cases[key], arts[0, key], verdict=expected, limit_ms=limit
        )
        check(
            all(arts[i, key] == arts[0, key] for i in range(5))
            and d["body_sha256"] == packet.fingerprint(common_request),
            "SDK common request differs from the enrolled artifacts or limits",
        )
        check(
            d["status"] == expected
            and d["launches"] == len(runs)
            and d["instances"] == instances
            and d["restarts"] == 0
            and d["scales"] == [list(prices[i].as_integer_ratio()) for i in range(5)],
            "inconsistent SDK decision",
        )
        observed = defaultdict(list)
        for i, cpu, raw_ms, status in runs:
            expected_guard = -(-Fraction(limit, 1) // prices[i])
            check(raw_ms == expected_guard, "wrong SDK integer native cutoff")
            value = cpu * prices[i]
            observed[i].append(
                value if status != "Time Limit Exceeded" and value <= limit * 1000000 else None
            )
        passed = []
        failed = 0
        for values in observed.values():
            valid = sorted(v for v in values if v is not None)
            check(len(values) in (2, 3), "wrong SDK worker repetition count")
            if len(valid) >= 2:
                check(len(values) == 3, "completion median cannot be known")
                passed.append(valid[1])
            else:
                check(len(values) - len(valid) >= 2, "unknown worker outcome")
                failed += 1
        if expected == "Time Limit Exceeded":
            check(
                failed >= 4 and d["reference_cpu_ns"] is None and not d["within_limit"],
                "incorrect SDK time limit",
            )
        else:
            check(
                len(observed) == 5
                and len(passed) >= 2
                and d["within_limit"]
                and Fraction(*d["reference_cpu_ns"]) == sorted(passed)[1],
                "wrong exact SDK charge",
            )
    return dict(
        instances=instances,
        models=models,
        prices=[list(prices[i].as_integer_ratio()) for i in range(5)],
        fixed=exact,
        sdk=decisions,
        actual_http=len(events),
        actual_native=sum(r["path"] == "/execute" for r in events),
    )


def compare(estimate, hashes, targets, ref):
    out = {}
    for mode in ("ordinary", "standard"):
        key, ns = ref[mode, targets]
        eligible = hashes == [key]
        if eligible:
            error = estimate / ns - 1
            out[mode] = dict(
                reference_ns=ns, signed_error=float(error), within_30=abs(error) <= Fraction(3, 10)
            )
        else:
            out[mode] = dict(reference_ns=ns, unavailable="canonical request bodies differ")
    return out


def evaluate():
    reg = read(HERE / "registration.json")
    follow = read(HERE / "compile-once.json")
    check(
        digest((HERE / "registration.json").read_bytes()) == REG
        and digest((HERE / "compile-once.json").read_bytes()) == SHARED
        and digest((HERE / "packet.py").read_bytes()) == reg["packet_sha256"]
        and digest((HERE / "bootstrap.py").read_bytes()) == reg["bootstrap_sha256"],
        "frozen product inputs differ",
    )
    cases = packet.read_packet(HERE)
    material = (HERE / "slot0-artifacts.json").read_bytes()
    check(
        digest(material) == follow["artifact_sha256"] and follow["artifact_slot"] == 0,
        "different originating artifact",
    )
    origin = HERE / "evidence/cloud-original"
    original = gzip.decompress((origin / "http.jsonl.gz").read_bytes())
    check(digest(original) == follow["original_http_sha256"], "original HTTP journal differs")
    compiled = {
        r["scenario"].split("/", 1)[1]: terminal(r["response_body"])["artifacts"]
        for r in map(json.loads, original.splitlines())
        if r["slot"] == 0 and r["path"] == "/compile"
    }
    check(compiled == json.loads(material), "follow-up bundle differs from actual slot 0 compile")
    ref_path = HERE / "standard-reference.json"
    check(
        digest(ref_path.read_bytes()) == "458fd8a4c2852187b3d252f4e591c77cd67a0979db7a1246dbea4a976a4d07c5",
        "different SDK calibration reference",
    )
    reference = read(ref_path)
    gce_root = HERE / "evidence/gce"
    platform, remove = read(gce_root / "platform.json"), read(gce_root / "cleanup.json")
    check(
        platform["machine_type"] == "n2d-standard-4"
        and platform["threads_per_core"] == 1
        and platform["oci_source_manifest_sha256"] == reg["image"].split("sha256:")[1]
        and remove["name"] == platform["name"]
        and remove["instance"] == platform["instance_id"]
        and remove["disk"] == platform["disk_id"]
        and remove["instance_http"] == remove["boot_disk_http"] == 404,
        "GCE source or cleanup differs",
    )
    boot_ids = set()
    all_instances = set()
    output = {}
    for label, folder, cloud_folder, artifacts, head in [
        ("original", gce_root, origin, None, ORIGINAL),
        ("compile_once", gce_root / "fixed", HERE / "evidence/cloud-shared", json.loads(material), FOLLOW),
    ]:
        ident, truth = gce(folder, reg, cases, artifacts)
        boot_ids.add(ident["boot_id"])
        observed = cloud(cloud_folder, reg, cases, artifacts, reference, head)
        check(all_instances.isdisjoint(observed["instances"]), "reused Cloud Run placement")
        all_instances.update(observed["instances"])
        for key, details in observed["fixed"].items():
            est = details.pop("estimate")
            details["estimate_ns"] = list(est.as_integer_ratio())
            details["reference_comparison"] = compare(est, details["body_hashes"], key, truth)
        for d in observed["sdk"]:
            if d["status"] == "Accepted":
                est = Fraction(*d["reference_cpu_ns"])
                d["reference_comparison"] = compare(est, [d["body_sha256"]], d["case"], truth)
        output[label] = observed
    check(len(boot_ids) == 1, "reference VM changed")
    return output


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--write", action="store_true")
    args = cli.parse_args()
    data = evaluate()
    raw = json.dumps(data, indent=2, sort_keys=True, allow_nan=False) + "\n"
    if args.write:
        (HERE / "results.json").write_text(raw)
    else:
        check((HERE / "results.json").read_text() == raw, "recorded results differ")
    for label, obs in data.items():
        print(label, obs["actual_http"], "HTTP exchanges", [(d["case"], d["status"]) for d in obs["sdk"]])
