"""Validate exact local executions or replay bound Cloud Run and pinned GCE receipts."""

import argparse
from collections import Counter, defaultdict
from hashlib import file_digest
from importlib.util import module_from_spec, spec_from_file_location
from io import BytesIO
import json
from pathlib import Path
import re
import sys

from plan import EXECUTES, HERE, LIMITS, REPEATS, packet, packet_cases, read_json, reference_schedule, require


def load_source(name, path):
    spec = spec_from_file_location(name, path)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def live_replay():
    return load_source("followup_live_replay", HERE.parent / "component-long-native/replay.py")


def score_clock(cases, observations):
    ancestor = HERE.parent / "component-confirmation240"
    sys.path.insert(0, str(ancestor))
    try:
        scorer = load_source("followup_gate", ancestor / "score.py")
    finally:
        sys.path.remove(str(ancestor))
    return scorer.score(cases, observations)


def sha(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def local_ordinary(cases, receipts, common):
    require(__debug__, "raw execution replay requires Python assertions")
    registered = {row["case_id"]: row for row in cases}
    checked = {}
    for row in receipts:
        name = row["case_id"]
        require(name in registered and name not in checked, f"unknown or duplicate execution for {name}")
        case = registered[name]
        require(row["request_sha256"] == case["request_sha256"], f"request digest for {name}")
        if row.get("transport_error") or row.get("http_status") != 200:
            checked[name] = dict(status="Unavailable", reason="transport")
            continue
        raw = row["response_body"].encode()
        require(packet.digest(raw) == row["response_sha256"], f"response digest for {name}")
        term = common._terminal(BytesIO(raw))
        if term["status"] != "Accepted":
            checked[name] = dict(status=term["status"], reason="target")
        else:
            account = common.require_match(term, case)
            checked[name] = dict(status="Accepted", cpu_ns=account["wait_target_ns"])
    totals = defaultdict(Counter)
    for name, case in registered.items():
        measured = checked.setdefault(name, dict(status="Unavailable", reason="missing"))
        for group in ("all", case["language"]):
            totals[group].update(enrolled=1, accepted=measured["status"] == "Accepted",
                                 unavailable=measured["status"] == "Unavailable")
    return dict(summaries=totals, cases=checked)


def verify_evidence(evidence):
    files = read_json(evidence / "sha256.json")
    for name, expected in files.items():
        path = evidence / name
        require(path.resolve().is_relative_to(evidence.resolve()) and
                ".." not in Path(name).parts and sha(path) == expected, f"evidence digest for {name}")
    required = ("freeze.json", "cloud/enrollment.json", "cloud/verified-inputs.json",
                "cloud/block-decisions.json", "cloud/independent-deletion.json",
                "gce/identity.json", "gce/platform.json", "gce/independent-deletion.json")
    require(set(required) <= set(files), "missing evidence receipt digest")
    for stem in ("cloud/http.jsonl", "gce/trials.jsonl", "gce/raw-sse.jsonl"):
        encodings = [stem + ext for ext in (".gz", ".xz") if (evidence / (stem + ext)).exists()]
        require(len(encodings) == 1 and encodings[0] in files, f"missing or ambiguous evidence journal {stem}")


def gce_references(directory, meta, schedule, reg, freeze, reg_sha, common):
    identity = common.read(directory / "identity.json")
    kernel, worker = identity["kernel"], identity["worker"]
    require(identity["runtime"] == "ordinary" and worker["affinity"] == [1]
            and kernel["cpu1_thread_siblings"] == "1" and kernel["models"] == ["AMD EPYC 7B13"],
            "reference runtime or pinned CPU differs from registration")
    require((identity["freeze"], identity["registration_sha256"]) == (freeze, reg_sha)
            and all(identity[key] == reg[key] for key in
                    ("server_sha256", "runtime_bundle_sha256", "request_manifest_sha256")),
            "reference worker inputs differ from registration")
    platform = common.read(directory / "platform.json")
    require((platform["cpu_platform"], platform["threads_per_core"], platform["oci_source_manifest_sha256"])
            == ("AMD Milan", 1, reg["image"].split("@sha256:")[1]), "reference platform differs from registration")
    deleted = common.read(directory / "independent-deletion.json")
    require(deleted["results"] == {"disks": 404, "instances": 404}
            and deleted["private_key_removed"], "missing independent GCE cleanup")
    samples = defaultdict(list)
    last = 0
    for row, frame in zip(common.lines(directory / "trials.jsonl.gz"),
                          common.lines(directory / "raw-sse.jsonl.gz"), strict=True):
        ordinal = row["ordinal"]
        require(last < ordinal == frame["ordinal"] <= len(schedule), "invalid reference frame ordinal")
        last = ordinal
        rep, name = schedule[ordinal - 1]
        case = meta[name]
        require((row["rep"], row["case"]) == (rep, name)
                and (row["boot_id"], row["worker_nonce"]) == (kernel["boot_id"], worker["worker_nonce"])
                and all(row[key] == case[key] for key in ("input_sha256", "request_sha256", "expected_sha256"))
                and row["artifacts"] == case["artifact_digests"], "reference receipt differs from frozen request or worker")
        raw = frame["response_body"].encode()
        require(packet.digest(raw) == row["sse_sha256"], f"reference SSE digest for {name}")
        if row["valid"]:
            measured = common.require_match(common._terminal(BytesIO(raw)), case)
            require(measured == row["accounting"] and measured["wait_target_ns"] == row["cpu_ns"],
                    f"reference CPU accounting for {name}")
            samples[name].append(row["cpu_ns"])
    return samples


def cloud_first(directory, meta, common):
    first = common.read(directory / "enrollment.json")[0]["instance"]
    estimates, attempts = {}, Counter()
    for row in common.lines(directory / "http.jsonl.gz"):
        if row["path"] != "/execute":
            continue
        name = row["phase"]
        attempts[name] += 1
        require(attempts[name] <= EXECUTES and row["request_sha256"] == meta[name]["request_sha256"],
                f"unexpected Cloud execution for {name}")
        if row["slot"] != 0 or name in estimates:
            continue
        estimates[name] = None
        if (not row.get("transport_error") and row["http_status"] == 200
                and row["response_instance"] == first and row.get("output_matches_oracle")):
            term = common._terminal(BytesIO(row["response_body"].encode()))
            if term["status"] == "Accepted":
                estimates[name] = common.require_match(term, meta[name])["wait_target_ns"]
    return estimates


def verify_registration(plan, reg):
    require(all(reg.get(key) == plan[key] for key in
                ("case_order", "request_manifest_sha256", "gce_order", "gce_repeats", "gce_schedule_sha256")),
            "registration and request plan differ")
    gate = reg.get("gate")
    acceptance = plan["acceptance"]
    require(isinstance(gate, dict) and gate.get("include_endpoints") is True
            and gate.get("absolute_error_ns") == acceptance["absolute_ns"]
            and gate.get("relative_error") == acceptance["relative"]
            and gate.get("combination") == acceptance["combination"]
            and gate.get("required_valid_inputs") == len(plan["case_order"]),
            "registration and acceptance gate differ")
    require(reg.get("direct_ordinary") == dict(clock="unmodified wait_target_ns", execute_attempt=1, slot=0),
            "registration and first ordinary comparator differ")
    require(reg["workers"] == 5 and reg["launches_per_worker"] * reg["workers"] == EXECUTES
            and reg["gce_repeats"] == REPEATS and reg["raw_watchdog_ms"] == LIMITS["time_ms"]
            and reg["profile"] == "standard-v1" and reg["clock"] == "component-startup-v1",
            "registration does not bind the ordinary startup comparison")


def replay(directory, registration, evidence):
    require(__debug__, "raw execution replay requires Python assertions")
    plan, cases = packet_cases(directory)
    meta = {case["case_id"]: case for case in cases}
    reg = read_json(registration)
    verify_registration(plan, reg)
    reg_sha = sha(registration)
    verify_evidence(evidence)
    freeze = read_json(evidence / "freeze.json")["commit"]
    require(isinstance(freeze, str) and re.fullmatch(r"[0-9a-f]{40}", freeze), "invalid acquisition commit")
    live = live_replay()
    common = live.common
    cloud = evidence / "cloud"
    startup = live.cloud(cloud, reg, meta, freeze, reg_sha)
    first = cloud_first(cloud, meta, common)
    schedule = list(reference_schedule(plan["case_order"], plan["gce_order"]))
    samples = gce_references(evidence / "gce", meta, schedule, reg, freeze, reg_sha, common)
    observations = []
    for name, case in meta.items():
        sdk, direct = startup[name].get("cpu"), first.get(name)
        observations.append(dict(case_id=name, request_sha256=case["request_sha256"], gce_samples_ns=samples[name],
                                 startup_valid=sdk is not None,
                                 startup_ns=list(sdk.as_integer_ratio()) if sdk is not None else None,
                                 ordinary_valid=direct is not None, ordinary_ns=direct))
    return score_clock(cases, observations)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    ordinary, timing, score = (sub.add_parser(mode) for mode in ("ordinary", "timing", "score"))
    for command, fields in ((ordinary, ("directory", "journal")), (timing, ("directory", "registration", "evidence")),
                            (score, ("directory", "observations"))):
        for field in fields:
            command.add_argument(field, type=Path)
    args = parser.parse_args()
    if args.mode == "timing":
        result = replay(args.directory, args.registration, args.evidence)
    elif args.mode == "ordinary":
        _, cases = packet_cases(args.directory)
        with args.journal.open("rb") as stream:
            result = local_ordinary(cases, map(json.loads, stream), live_replay().common)
    else:
        _, cases = packet_cases(args.directory)
        result = score_clock(cases, read_json(args.observations)["cases"])
    sys.stdout.buffer.write(packet.pretty(result))
