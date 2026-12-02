"""Replay the matched-worker SDK against every recorded HTTP exchange."""
import argparse
import base64
from collections import Counter, defaultdict, deque
from email.message import Message
from fractions import Fraction
import gzip
from io import BytesIO
import json
from pathlib import Path
from statistics import median
import sys
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
EVIDENCE = HERE / "evidence"
sys.path.insert(0, str(HERE.parents[2] / "python"))
sys.path.insert(0, str(HERE.parent / "cloud-run-live-quorum"))
from aonohako.http_fleet import CLOCK_PROFILE, HTTPWorker, INSTANCE
from aonohako.milan import PROFILE, judge_milan
from coordinator import artifacts, digest, originals, require

SERVER = "a08f26d453ba4215417eabece64324cf334b3b80280d75e4da6030c9f0bee2c2"
REFERENCE = "39ef3005b14c8327431da214026469ccbde796b84271d9128bf609c4180ffaa4"


def load(name):
    return json.loads((EVIDENCE / name).read_bytes())


def enrollment(name, used):
    rows = sorted(load(f"{name}-enrollment.json"), key=lambda row: row["slot"])
    require(len(rows) == 12, "unverified trial size")
    for i, r in enumerate(rows):
        ids = (r["uid"], r["revision_uid"], r["service"], r["revision"])
        require(all(ids) and not used.intersection(ids) and r["revision"].split("/")[-3] == r["service"]
                and r["slot"] == i and r["absent_before"] and r["service_http"] == r["revision_http"] == 404
                and r["anonymous_http"] in (401, 403) and r["settings"]["cpu"] in ("1", "1000m")
                and r["settings"] == dict(boost=False, concurrency=1, cpu=r["settings"]["cpu"],
                            gen="EXECUTION_ENVIRONMENT_GEN2", max_instances=1, memory="2Gi"),
                "different or reused worker placement")
        used.update(ids)
        if "instance" in r:
            info = r["install"]
            require(r["instance"] and r["instance"] not in used and info["service"] == r["service"]
                    and r["revision"].endswith("/" + info["revision"])
                    and info["cpu_model"] == r["cpu_model"] and info["server_sha256"] == SERVER
                    and info["pinned_cpu"] == min(info["available_affinity"]), "different commissioned worker")
            used.add(r["instance"])
    return rows


class SlotOpener:
    def __init__(self, placement, wire):
        self.worker, self.wire = placement, wire

    def open(self, request, timeout):
        entry = self.wire.popleft()
        headers = {k.lower(): v for k, v in request.header_items()}
        path = urlsplit(request.full_url).path
        require(entry["slot"] == self.worker["slot"] and entry["path"] == path
                and entry["request_sha256"] == digest(request.data or b"") and entry["method"] == request.get_method()
                and entry["expected_instance"] == headers.get(INSTANCE.lower())
                and entry["response_instance"] == self.worker["instance"] and entry["elapsed_ns"] > 0,
                "different request bytes, slot or native process")
        response = BytesIO(entry["response_body"].encode())
        response.status = entry["response_status"]
        response.headers = Message()
        response.headers[INSTANCE] = entry["response_instance"]
        response.headers["Content-Type"] = entry["content_type"]
        if entry["response_profile"] is not None:
            response.headers[CLOCK_PROFILE] = entry["response_profile"]
        if path == "/execute":
            require(response.status == 200 and entry["operation"] == "execute"
                    and entry["raw_limit_ms"] == json.loads(request.data)["limits"]["time_ms"], "different cutoff")
        else:
            require(path == "/internal/worker-instance" and response.status == 204
                    and entry["response_profile"] == self.worker["profile"], "different discovery")
        return response


def submission(row, limit):
    binary = row["language"] == "CPP20"
    data = artifacts()[row["program_sha256"]]
    body = dict(lang=row["language"], problem_id=row["problem"], stdin=row["stdin"], expected_stdout=row["expected_stdout"],
                emit_logs=True, binaries=[dict(name="Main" if binary else "Main.py", mode="exec" if binary else "text",
                data_b64=base64.b64encode(data).decode())], limits=dict(time_ms=2000, memory_mb=768, wall_time_ms=5000))
    require(digest(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()) == row["body_sha256"],
            "different submitted program or input")
    body["limits"]["time_ms"] = limit
    return body


def replay():
    used = set()
    initial = enrollment("initial", used)
    require(all("instance" in r and r["profile"] is None and r["cpu_model"] != "AMD EPYC 7B13" for r in initial)
            and load("initial-outcome.json") == {"eligible": False}, "different initial availability outcome")
    functional = enrollment("functional", used)
    eligible = next(r for r in functional if r["cpu_model"] == "AMD EPYC 7B13")
    witness = next(r for r in functional if r["cpu_model"] != "AMD EPYC 7B13")
    participants = [r for r in functional if "instance" in r]
    require(participants == sorted([eligible, witness], key=lambda r: r["slot"]) and eligible["profile"] == PROFILE
            and eligible["slot"] // 3 == (len(functional)-1) // 3 and witness["profile"] is None,
            "different positive-path enrollment")
    raw = gzip.decompress((EVIDENCE / "reference-trials.jsonl.gz").read_bytes())
    require(digest(raw) == REFERENCE, "different pinned reference journal")
    reference = defaultdict(list)
    for r in map(json.loads, raw.splitlines()):
        reference[r["case"]].append(r["native"]["cpu_time_ns"])
    require(set(reference) == set(originals()) and all(len(times) == 7 for times in reference.values()),
            "incomplete pinned reference")
    recorded = load("functional-outcome.json")
    require(recorded["eligible"] and recorded["slot"] == eligible["slot"], "different selected worker")
    journal = list(map(json.loads, gzip.decompress((EVIDENCE / "functional-http.jsonl.gz").read_bytes()).splitlines()))
    require([r["ordinal"] for r in journal] == list(range(1, len(journal)+1)), "missing HTTP calls")
    wire = deque(journal)
    workers = []
    for r in participants:
        worker = HTTPWorker(f"https://slot-{r['slot']}.example", dict)
        worker.opener = SlotOpener(r, wire)
        workers.append(worker)
    rows = []
    schedule = [(r, limit) for limit in (2000, 1, 80) for r in originals().values()
                if limit != 80 or r["solver"] in ("radix", "radix-ties")]
    for (row, limit), expected in zip(schedule, recorded["cases"], strict=True):
        before = len(wire)
        verdict = judge_milan(workers, submission(row, limit), limit)
        observed = expected["normalized_ns"]
        value = Fraction(*observed) if observed else None
        count = before - len(wire)
        calls = journal[len(journal)-before:len(journal)-before+count]
        case = f"{row['solver']}-{limit}"
        require(expected["case"] == case and expected["limit"] == limit and expected["slot"] == eligible["slot"]
                and expected["elapsed_ns"] >= sum(r["elapsed_ns"] for r in calls)
                and all(r["scenario"] == case for r in calls) and verdict.instances == (eligible["instance"],)
                and verdict.status == expected["status"] and verdict.within_limit == expected["cpu_within_limit"]
                and verdict.reference_cpu_ns == value and verdict.launches == 3 and verdict.restarts == 0,
                "live SDK result differs")
        result = dict(case=case, status=verdict.status, reference_cpu_ns=observed, elapsed_ns=expected["elapsed_ns"])
        if limit == 1:
            require(verdict.status == "Time Limit Exceeded" and value is None, "missing confirmed CPU cutoff")
        if limit == 2000:
            want = "Wrong Answer" if row["solver"] == "radix-ties" else "Accepted"
            require(verdict.status == want and value is not None, "lost native verdict or completed CPU time")
            truth = median(reference[row["case"]])
            error = value / truth - 1
            result.update(gce_ns=truth, relative_error=float(error), within_30=abs(error) <= Fraction(3, 10))
        rows.append(result)
    require(not wire, "unconsumed HTTP calls")
    return dict(cases=rows, http_calls=dict(Counter(r["operation"] for r in journal)),
                unavailable_slots=len(initial), functional_slots=len(functional), selected_slot=eligible["slot"])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--write", action="store_true")
    args = cli.parse_args()
    result = json.dumps(replay(), indent=2, sort_keys=True) + "\n"
    dest = HERE / "results.json"
    if args.write:
        dest.write_text(result)
    elif dest.read_text() != result:
        raise SystemExit("published SDK decisions differ")
    print("Verified the placement failure, the selected boot, and all 16 live judgments.")
