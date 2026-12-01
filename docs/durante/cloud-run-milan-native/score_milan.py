"""Verify resource selection, native execute receipts and exact pinned CPU comparisons."""
import argparse
import base64
from fractions import Fraction
import gzip
import json
from pathlib import Path
from statistics import median
import sys

HERE = Path(__file__).resolve().parent
QUORUM = HERE.parent / "cloud-run-live-quorum"
sys.path.insert(0, str(QUORUM))
from coordinator import artifacts, digest, originals, require
from pinned_comparison import SOLVERS, pinned_samples
from replay import read

sys.path.insert(0, str(HERE.parent / "cloud-run-affinity-clock"))
from estimate_milan import DENOMINATOR, MODEL, NUMERATOR

sys.path.insert(0, str(HERE.parent / "cloud-run-native-cutoffs"))
from guest import result_events


def request(row, program):
    native = row["language"] == "CPP20"
    body = dict(lang=row["language"], problem_id=row["problem"], stdin=row["stdin"],
                expected_stdout=row["expected_stdout"], emit_logs=True,
                binaries=[dict(name="Main" if native else "Main.py", mode="exec" if native else "text",
                               data_b64=base64.b64encode(program).decode())],
                limits=dict(time_ms=2000, memory_mb=768, wall_time_ms=5000))
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":")).encode()
    require(digest(canonical) == row["body_sha256"], "different native request")
    return digest(json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode())


def check_placements(workers, removed):
    require(len(workers) in (3, 6, 9, 12) and len(workers) == len(removed), "unexpected enrollment")
    eligible, used = [], set()
    for i, (w, deletion) in enumerate(zip(workers, removed, strict=True)):
        rev, = w["revisions"]
        ids = [w["service"], w["uid"], rev["name"], rev["uid"]]
        require(all(ids) and not used.intersection(ids) and len(set(ids)) == 4, "reused placement")
        used.update(ids)
        require(w["slot"] == deletion["slot"] == i and w["absent_before"] and w["stage"] == "commission"
                and w["unauthenticated_status"] in (401, 403) and w["settings"]["cpu"] in ("1", "1000m")
                and w["settings"]["memory"] == "2Gi" and w["settings"]["max_instances"] == 1
                and w["settings"]["concurrency"] == 1 and w["settings"]["gen"] == "EXECUTION_ENVIRONMENT_GEN2"
                and w["settings"]["boost"] is False and rev["name"].split("/")[-3] == w["service"]
                and deletion["name"] == w["service"] and deletion["uid"] == w["uid"]
                and deletion["deleted_http"] == 404 and deletion["revisions"] == [dict(rev, deleted_http=404)],
                "invalid enrollment or cleanup receipt")
        if w["cpu_model"] == MODEL:
            eligible.append(i)
    require(eligible and eligible[0] // 3 == (len(workers) - 1) // 3, "unexpected stopping batch")
    return workers[eligible[0]]


def replay():
    evidence = HERE / "evidence"
    workers = read(evidence / "enrollment.json")
    chosen = check_placements(workers, read(evidence / "cleanup.json"))
    protocol = read(evidence / "protocol.json")
    enrolled = read(QUORUM / "registration.json")
    install = chosen["install"]
    require(protocol["scale"] == [NUMERATOR, DENOMINATOR] and protocol["image"] == enrolled["image"]
            and install["cpu_model"] == MODEL and install["service"] == chosen["service"]
            and chosen["revisions"][0]["name"].endswith("/" + install["revision"])
            and install["pinned_cpu"] == min(install["available_affinity"])
            and install["work_root_bytes"] == 256 << 20
            and all(install[k + "_sha256"] == protocol["files"][k]["sha256"] for k in ("panel", "runtime", "server")),
            "different installed worker or conversion")
    expected = read(evidence / "outcome.json")
    instance = expected["instance"]
    require(expected["eligible"] and expected["slot"] == chosen["slot"] and instance == chosen["instance"],
            "different selected worker")
    public = originals()
    samples = pinned_samples(enrolled, {c["solver"]: c for c in enrolled["cases"] if c["solver"] in SOLVERS})
    with gzip.open(evidence / "http.jsonl.gz", "rt") as src:
        calls = list(map(json.loads, src))
    require(len(calls) == 22 and [c["ordinal"] for c in calls] == list(range(1, 23)), "wrong call sequence")
    results = []
    rows = zip(enrolled["cases"], protocol["cases"], expected["cases"], strict=True)
    for index, (c, frozen, claimed) in enumerate(rows):
        key = c["case"]
        orig = public[key]
        require(orig == (c | {"stdin": orig["stdin"]}) and frozen == {k: orig[k] for k in ("case", "body_sha256", "program_sha256", "input_sha256", "stdin")}
                and digest(orig["stdin"].encode()) == orig["input_sha256"], "different input or program")
        wire = request(orig, artifacts()[orig["program_sha256"]])
        times = []
        for call in calls[3 * index:3 * index + 3]:
            require(call["slot"] == chosen["slot"] and call["scenario"] == key and call["method"] == "POST"
                    and call["operation"] == "execute" and call["path"] == "/execute"
                    and call["expected_instance"] == call["response_instance"] == instance
                    and call["raw_limit_ms"] == 2000 and call["response_status"] == 200
                    and call["content_type"].split(";")[0] == "text/event-stream" and call["elapsed_ns"] > 0
                    and call["request_sha256"] == wire, "different request or unbound response")
            result, stdout = result_events(call["response_body"].encode())
            cpu = result["cpu_time_ns"]
            status = "Accepted" if orig["correct"] else "Wrong Answer"
            require(result["status"] == status and stdout == orig["solver_stdout"] and result["exit_code"] == 0
                    and result["cpu_accounting"]["selected_source"] == "wait_rusage"
                    and type(cpu) is int and cpu == result["cpu_accounting"]["wait_target_ns"] > 0,
                    "incomplete native process CPU receipt")
            times.append(cpu)
        estimate = Fraction(NUMERATOR, DENOMINATOR) * median(times)
        require(claimed == dict(case=key, status=status, native_ns=times,
                                normalized_ns=list(estimate.as_integer_ratio())), "different reported time")
        comparison = {}
        for boot, ns in samples.get(orig["solver"], {}).items():
            truth = median(ns)
            error = estimate / truth - 1
            comparison[boot] = dict(pinned_ns=truth, error=float(error), within_30=abs(error) <= Fraction(3, 10))
        results.append(dict(case=key, status=status, estimate_ns=estimate.as_integer_ratio(), reference=comparison))
    last = calls[-1]
    require(last["operation"] == "identity" and last["method"] == "GET" and last["path"] == "/internal/worker-instance"
            and last["slot"] == chosen["slot"] and last["response_instance"] == instance
            and last["response_status"] == 204, "worker changed during trial")
    return dict(placements=[w["cpu_model"] for w in workers], slot=chosen["slot"], cases=results,
                native_executions=21, removed_services=len(workers), removed_revisions=len(workers))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    raw = json.dumps(replay(), indent=2, sort_keys=True) + "\n"
    output = HERE / "results.json"
    if args.write:
        output.write_text(raw)
    elif output.read_text() != raw:
        raise SystemExit("stored native comparison differs")
    print("Verified the enrolled worker, each of 21 native results, both pinned comparisons and resource cleanup.")
