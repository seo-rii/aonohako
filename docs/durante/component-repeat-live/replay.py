"""Replay both fixed repeat-count cohorts through one independent exact clock."""
import argparse
from collections import defaultdict
from fractions import Fraction
import gzip
from hashlib import sha256
import importlib.util
from itertools import groupby
import json
from pathlib import Path
import re
from statistics import median

import score


PRICE = Fraction(13852773, 9344)
COMPONENTS = ("user_ns", "system_ns")
CONTROL_RECEIPT = "59509e48287d0eefed16f42d13f1fd24bac33166625876ae6d19d60cb369071b"
CONTROL_REFERENCE = "04f032c5bfc667b4a39354afc127634d036326e9aafa0e90167eaadcc793b218"
NONCE = re.compile(r"[0-9a-f]{32}")
COMMIT = re.compile(r"[0-9a-f]{40}")
SHA256 = re.compile(r"[0-9a-f]{64}")
DISCOVER, PROBE, EXECUTE = "/internal/worker-instance", "/internal/clock-probes", "/execute"


def raw(path):
    data = path.read_bytes()
    return gzip.decompress(data) if path.suffix == ".gz" else data


def digest(data):
    return sha256(data).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def natural(value):
    return type(value) is int and value >= 0


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    imported = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(imported)
    return imported


def verify_registration(registration):
    order = score.registered_order(registration)
    score.require(registration["expected_target_executions_per_cohort"] == 540
                  and registration["repeats_per_slot"] == score.PER_BLOCK
                  and registration["blocks_per_case"] == score.BLOCKS
                  and registration["native_repeats"] == score.NATIVE_REPEATS
                  and tuple(registration["cohort_order"]) == score.COHORTS
                  and tuple(registration["candidate_repeats"]) == score.COUNTS
                  and registration["tolerance_percent"] == score.TOLERANCE
                  and order["a"] != order["b"],
                  "wrong frozen repeat counts")
    score.require(registration["raw_watchdog_ms"] == 12000 and registration["accepted_limit_ms"] == 6000,
                  "wrong frozen product constraints")
    return order


def ordinary_reference(trials, audit, reg, cases, artifact_digests):
    journal = raw(trials)
    receipt = audit.read_bytes()
    score.require(digest(journal) == reg["gce_http_sha256"]
                  and digest(receipt) == reg["gce_audit_sha256"], "wrong sealed ordinary GCE reference")
    identity = json.loads(receipt)
    score.require(identity["rows"] == 224 and identity["qualifying_cases"] == 32
                  and identity["receipts_sha256"]["trials.jsonl"] == reg["gce_http_sha256"]
                  and identity["artifacts_sha256"] == reg["compiler_artifacts_sha256"]
                  and identity["server_sha256"] == reg["server_sha256"]
                  and identity["runtime_bundle_sha256"] == reg["runtime_bundle_sha256"]
                  and identity["cleanup"] == {"instances": 404, "disks": 404}, "incomplete pinned native audit")
    groups = defaultdict(list)
    sequence = defaultdict(list)
    rows = [json.loads(line) for line in journal.splitlines()]
    score.require(len(rows) == identity["rows"], "wrong GCE row count")
    for n, row in enumerate(rows, 1):
        score.require(row["ordinal"] == n and row["valid"] is True and row["status"] == "Accepted"
                      and row["worker_nonce"] == identity["worker_nonce"] and row["mode"] == "ordinary"
                      and row["artifacts_sha256"] == identity["artifacts_sha256"]
                      and row["artifacts"] == artifact_digests[row["case"]]
                      and row["stdout_sha256"] == digest(cases[row["case"]]["expected"])
                      and row["stdout_bytes"] == len(cases[row["case"]]["expected"])
                      and row["exit_code"] == 0 and row["verdict_source"] == "stdout"
                      and row["selected_source"] == "wait_rusage" and type(row["cpu_ns"]) is int
                      and 0 < row["cpu_ns"] == row["wait_user_ns"] + row["wait_system_ns"] - row["rusage_baseline_ns"],
                      "invalid GCE row")
        groups[row["case"]].append(row["cpu_ns"])
        sequence[row["case"]].append(row["rep"])
    score.require(len(groups) == 32 and score.CASES <= groups.keys(), "missing native cases")
    for name, values in groups.items():
        score.require(sequence[name] == list(range(1, score.NATIVE_REPEATS + 1))
                      and median(values) == identity["medians"][name]["cpu_ns"],
                      f"wrong native median or repetitions for {name}")
    return {name: groups[name] for name in score.CASES}


def calibration_prices(data, references):
    score.require(data["runtime_profile"] == "standard-v1" and data["thp_disabled"] == 1
                  and data["pypy_nursery_bytes"] == 4194304
                  and data["reference_sha256"] == CONTROL_RECEIPT, "wrong calibration environment")
    totals, components = data["probes"], data["component_probes"]
    score.require(len(references) == 24 and set(totals) == set(components) == set(references),
                  "missing frozen boot controls")
    ratios = defaultdict(list)
    for name, samples in components.items():
        score.require(len(totals[name]) == len(samples) == 3, "wrong boot repeat count")
        for row, total in zip(samples, totals[name], strict=True):
            score.require(all(natural(row[k]) for k in COMPONENTS) and type(total) is int and total > 0
                          and sum(row[k] for k in COMPONENTS) == total, "inconsistent boot CPU counters")
        for key in COMPONENTS:
            clock = references[name][key]
            score.require(type(clock) is int and clock > 0, "missing positive pinned boot reference")
            denominator = median(row[key] for row in samples)
            if denominator:
                ratios[key].append(Fraction(clock, denominator))
    # A zero denominator keeps its place as an unbounded upper ratio.
    prices = {}
    for key in COMPONENTS:
        finite = sorted(ratios[key])
        score.require(len(finite) >= 13, "the fixed middle component rates are unavailable")
        prices[key] = (finite[11] + finite[12]) / 2
    return prices


def price_receipt(record, scale, case, limit, request_sha256):
    out = record["terminal"]
    score.require(record["request_sha256"] == request_sha256 and out["status"] == "Accepted"
                  and out["verdict_source"] == "stdout" and type(out["exit_code"]) is int and out["exit_code"] == 0
                  and record["stdout_sha256"] == digest(case["expected"])
                  and record["stdout_bytes"] == len(case["expected"]), "invalid enrolled program receipt")
    accounting = out["cpu_accounting"]
    fields = ("wait_user_ns", "wait_system_ns", "wait_minor_faults", "wait_max_rss_kb",
              "rusage_baseline_user_ns", "rusage_baseline_system_ns", "rusage_baseline_ns", "wait_target_ns")
    score.require(all(natural(accounting[k]) for k in fields) and accounting["selected_source"] == "wait_rusage",
                  "missing exact product rusage")
    user, system = accounting["wait_user_ns"], accounting["wait_system_ns"]
    pre_user, pre_system = accounting["rusage_baseline_user_ns"], accounting["rusage_baseline_system_ns"]
    baseline = accounting["rusage_baseline_ns"]
    score.require(pre_user <= user and pre_system <= system and pre_user + pre_system == baseline
                  and type(out["cpu_time_ns"]) is int
                  and 0 < user + system - baseline == accounting["wait_target_ns"] == out["cpu_time_ns"] <= limit * 1_000_000,
                  "inconsistent rusage accounting or product cutoff")
    credit = PRICE * min(accounting["wait_minor_faults"], Fraction(accounting["wait_max_rss_kb"], 4))
    amount = scale["user_ns"] * user + max(0, scale["system_ns"] * system - credit)
    score.require(amount > 0, "nonpositive completed common clock")
    return amount


def enroll_receipts(directory, cohort, registration, expected_digest):
    plan = read(directory / "confirmed-freeze.json")
    workers = read(directory / "enrollment.json")
    cleanup = read(directory / "independent-deletion.json")
    score.require(plan["registration_sha256"] == expected_digest and COMMIT.fullmatch(plan["commit"])
                  and plan["cohort"] == cohort
                  and len(workers) == len(cleanup) == 5, "wrong public freeze or worker count")
    identities = []
    envelope = dict(cpu="1", memory="2Gi", concurrency=1, max_instances=1,
                    gen2=True, boost=False, operator_profile="standard-v1")
    for slot, (worker, deleted) in enumerate(zip(workers, cleanup, strict=True)):
        score.require(worker["slot"] == deleted["slot"] == slot and worker["freeze"] == plan["commit"]
                      and worker["cohort"] == cohort and worker["service"].startswith(f"aono-clock-repeat-{cohort}-")
                      and worker["absent_before"] is True and worker["unauthenticated_status"] == 403
                      and worker["settings"] == envelope, "enrolled worker envelope differs")
        score.require(worker["uid"] == deleted["uid"] and worker["service"] == deleted["name"]
                      and deleted["deleted_http"] == 404 and len(worker["revisions"]) == 1
                      and deleted["revisions"] == [dict(worker["revisions"][0], deleted_http=404)],
                      "incomplete separate Cloud service or revision deletion")
        install = worker["install"]
        score.require(install["server_sha256"] == registration["server_sha256"]
                      and install["panel_sha256"] == registration["calibration_panel_sha256"]
                      and install["runtime_sha256"] == registration["runtime_bundle_sha256"]
                      and install["service"] == worker["service"]
                      and install["revision"] == worker["revisions"][0]["name"].rsplit("/", 1)[1]
                      and install["pinned_cpu"] in install["available_affinity"]
                      and bool(install["cpu_model"]), "different bootstrap data")
        score.require(NONCE.fullmatch(worker["instance"]), "invalid worker identity")
        identities.append((worker["instance"], worker["uid"], worker["service"], worker["revisions"][0]["uid"]))
    score.require(all(len(set(values)) == 5 for values in zip(*identities, strict=True)),
                  "duplicate worker, service, or revision")
    return plan["commit"], identities


def wire_digest(value):
    return digest(json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode())


def run_one(directory, cohort, registration, reg_digest, packet, cases, artifacts, calibration):
    plan, identities = enroll_receipts(directory, cohort, registration, reg_digest)
    instance_ids = [item[0] for item in identities]
    order = registration["case_order_by_cohort"][cohort]
    path = directory / "http.jsonl"
    if not path.is_file():
        path = directory / "http.jsonl.gz"
    data = raw(path)
    rows = [json.loads(line) for line in data.splitlines()]
    phases = [("warmup", None), *((key, block) for key in order for block in range(score.BLOCKS))]
    groups = [(key, list(group)) for key, group in groupby(rows, lambda row: (row["phase"], row["block"]))]
    score.require([key for key, _ in groups] == phases, f"{cohort}: wrong observed phase order")

    decisions = read(directory / "block-decisions.json")
    warmup = read(directory / "warmup.json")
    score.require([(value["case"], value["block"]) for value in decisions] == phases[1:]
                  and warmup["cohort"] == cohort and type(warmup["elapsed_ns"]) is int
                  and warmup["elapsed_ns"] > 0, "wrong stock decision list or warm-up")
    slots, scales = defaultdict(lambda: defaultdict(list)), {}
    n_exec = 0
    for n, row in enumerate(rows, 1):
        slot = row["slot"]
        score.require(row["ordinal"] == n and row["cohort"] == cohort and row["mode"] == "parallel"
                      and type(slot) is int and slot in score.SLOTS,
                      "invalid HTTP receipt order or cohort mode")
        discover = row["path"] == DISCOVER
        score.require(row["response_instance"] == instance_ids[slot]
                      and row["expected_instance"] == (None if discover else instance_ids[slot])
                      and row["http_status"] == (204 if discover else 200)
                      and type(row["elapsed_ns"]) is int and row["elapsed_ns"] > 0, "unbound HTTP receipt")
        score.require(SHA256.fullmatch(row["response_sha256"])
                      and (not discover or row["request_sha256"] == row["response_sha256"] == digest(b"")),
                      "invalid HTTP body digest")
    for phase, group in groups:
        key, block = phase
        if block is not None:
            original = packet.execute_request(key, cases[key], artifacts[key], limit_ms=registration["accepted_limit_ms"])
            watchdog = dict(original, limits=dict(original["limits"], time_ms=registration["raw_watchdog_ms"]))
            request_sha = wire_digest(watchdog)
        for slot in score.SLOTS:
            own = [row for row in group if row["slot"] == slot]
            if block is None:
                score.require([row["path"] for row in own] == [DISCOVER, PROBE, DISCOVER]
                              and all(row["rep"] is None for row in own), "wrong slot boot sequence")
                request = {"slot": slot, "runtime_profile": "standard-v1", "include_component_probes": True}
                score.require(own[1]["request_sha256"] == wire_digest(request), "wrong boot request")
                scales[slot] = calibration_prices(own[1]["body"], calibration)
                continue
            score.require([row["path"] for row in own] == [DISCOVER, EXECUTE, EXECUTE, EXECUTE, DISCOVER]
                          and [row["rep"] for row in own] == [None, 0, 1, 2, None], "wrong per-slot receipt sequence")
            slots[key][slot].extend(price_receipt(row, scales[slot], cases[key], registration["raw_watchdog_ms"], request_sha)
                                    for row in own[1:-1])
            n_exec += 3
        if block is not None:
            stock = decisions[order.index(key) * 3 + block]
            # The last two observations are checked for provenance and stock SDK
            # correctness. All score candidates use only their own fixed prefix.
            recomputed = sorted(median(values[block * 3:block * 3 + 3]) for values in slots[key].values())[1]
            score.require(stock["status"] == "Accepted" and stock["launches"] == 15 and stock["restarts"] == 0
                          and stock["cohort"] == cohort and stock["instances"] == instance_ids
                          and type(stock["elapsed_ns"]) is int and stock["elapsed_ns"] > 0
                          and stock["original_request_sha256"] == packet.fingerprint(original)
                          and Fraction(*stock["reference_cpu_ns"]) == recomputed
                          and recomputed <= registration["accepted_limit_ms"] * 1_000_000,
                          "stock SDK result differs from independent price")
    score.require(n_exec == 540 and len(rows) == 915, "incomplete cohort launch counts")
    audit = dict(freeze=plan, http_sha256=digest(data), http_rows=len(rows), execution_rows=n_exec,
                 warmup_elapsed_ns=warmup["elapsed_ns"],
                 boot_probes=sum(row["path"] == PROBE for row in rows),
                 block_decisions=len(decisions), cleanup=read(directory / "independent-deletion.json"))
    return slots, identities, audit


def replay(registration, parent, compiled, control_reference, native_trials, native_audit, cohorts):
    reg_bytes = registration.read_bytes()
    reg = json.loads(reg_bytes)
    verify_registration(reg)
    code = Path(__file__).resolve().parent
    score.require(digest((code / "score.py").read_bytes()) == reg["score_sha256"]
                  and digest((code / "test_score.py").read_bytes()) == reg["test_score_sha256"],
                  "different registered scoring code or tests")
    parent_reg = (parent / "registration.json").read_bytes()
    packet_path = parent / "packet.py"
    score.require(digest(parent_reg) == reg["parent_registration_sha256"]
                  and digest(packet_path.read_bytes()) == json.loads(parent_reg)["packet_sha256"],
                  "altered parent packet or registration")
    case_module = module("repeat_case_packet", packet_path)
    cases = case_module.read_packet(parent)
    artifact_bytes = compiled.read_bytes()
    score.require(digest(artifact_bytes) == reg["compiler_artifacts_sha256"], "changed original compile artifacts")
    artifacts = json.loads(artifact_bytes)
    score.require(set(cases) == set(artifacts), "inconsistent case and artifact envelopes")
    artifact_digests = {name: case_module.artifact_digests(case, artifacts[name]) for name, case in cases.items()}
    control_bytes = control_reference.read_bytes()
    score.require(digest(control_bytes) == CONTROL_REFERENCE, "different pinned boot reference")
    controls = json.loads(control_bytes)["medians"]
    reference = ordinary_reference(native_trials, native_audit, reg, cases, artifact_digests)
    samples, all_ids, audited = {}, [], {}
    for cohort in score.COHORTS:
        samples[cohort], identities, audited[cohort] = run_one(
            cohorts[cohort], cohort, reg, digest(reg_bytes), case_module, cases, artifacts, controls)
        all_ids.extend(identities)
    score.require(len({value["freeze"] for value in audited.values()}) == 1
                  and all(len(set(values)) == 10 for values in zip(*all_ids, strict=True)),
                  "cohorts did not enroll distinct independent workers under one freeze")
    result = score.compare(reg, samples, reference)
    score.require(result["actual_target_launches"] == sum(value["execution_rows"] for value in audited.values()),
                  "actual launch coverage differs from model")
    result["audit"] = audited
    result["registration_sha256"] = digest(reg_bytes)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("registration", "parent", "compiled", "control-reference", "native-trials",
                "native-audit", "cohort-a", "cohort-b"):
        parser.add_argument("--" + arg, type=Path, required=True)
    args = parser.parse_args()
    result = replay(args.registration, args.parent, args.compiled, args.control_reference, args.native_trials,
                    args.native_audit, {"a": args.cohort_a, "b": args.cohort_b})
    print(json.dumps(result, indent=2, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
