"""Replay the native HTTP client across the five-worker replacement experiment."""
import argparse
from collections import Counter, deque
from email.message import Message
import gzip
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from statistics import mean
import sys
from urllib.error import HTTPError
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "python"))
from aonohako.fleet import FleetClock
from aonohako.http_fleet import HTTPWorker, INSTANCE, REFERENCE_RECEIPT, fixed_reference

FREEZE = "a106209a4e7df15e7dd1ad5ee5d877f8879fa977"
SERVER_SHA = "2ac07ead4a1e3793afd07fca239f0342a4de3294ce27b8b7ef66a58481c7062e"
BOOTSTRAP_SHA = "fbc593d3cc6021d6b42c8408b048190f7f6b5bda346c1ae980c7bfdc43dd0c23"
PROTOCOL_SHA = "a42fc6797dd4e6a751e4c9b85f2dc1cd2b735a0dbe12821991fd721e627c0b66"
PATHS = {"/internal/worker-instance": "identity", "/internal/clock-probes": "probes", "/execute": "execute"}


def check(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return sha256(data).hexdigest()


class WireResponse(BytesIO):
    def __init__(self, row):
        super().__init__(row["response_body"].encode())
        self.status = row["response_status"]
        self.headers = Message()
        if row.get("content_type"):
            self.headers["Content-Type"] = row["content_type"]
        if row.get("response_instance"):
            self.headers[INSTANCE] = row["response_instance"]


class Wire:
    """Consume all five slots' original HTTP operations through one ordered queue."""
    def __init__(self, rows):
        self.rows = deque(rows)
        self.ordinal = 0
        self.scenario = None

    def open(self, slot, request):
        check(bool(self.rows), "unexpected client request after the journal ended")
        row = self.rows.popleft()
        self.ordinal += 1
        path = urlsplit(request.full_url).path
        body = request.data or b""
        expected = dict((k.lower(), v) for k, v in request.header_items()).get(INSTANCE.lower())
        raw_limit = json.loads(body)["limits"]["time_ms"] if path == "/execute" else None
        fields = dict(ordinal=self.ordinal, scenario=self.scenario, slot=slot, operation=PATHS[path],
                      method=request.get_method(), path=path, expected_instance=expected,
                      raw_limit_ms=raw_limit, request_sha256=digest(body))
        for key, value in fields.items():
            check(key in row and row[key] == value, f"wire record {self.ordinal} differs at {key}")
        check(type(row["elapsed_ns"]) is int and row["elapsed_ns"] > 0, "invalid wire duration")
        response = WireResponse(row)
        if response.status >= 400:
            raise HTTPError(request.full_url, response.status, "recorded worker error", response.headers, response)
        return response


class SlotOpener:
    def __init__(self, slot, wire):
        self.slot, self.wire = slot, wire

    def open(self, request, timeout):
        return self.wire.open(self.slot, request)


def replay_wire(protocol, rows, recorded):
    wire = Wire(rows)
    workers = []
    for slot in range(5):
        worker = HTTPWorker(f"https://slot{slot}.invalid", dict)
        worker.opener = SlotOpener(slot, wire)
        workers.append(worker)
    clock = FleetClock(fixed_reference(), workers)
    scenarios = []
    initial, replacement = None, None
    for case, evidence in zip(protocol["cases"], recorded, strict=True):
        name, submission = case["id"], case["request"]
        limit = submission["limits"]["time_ms"]
        start = wire.ordinal
        wire.scenario = name
        verdict = clock.judge(submission, limit)
        operations = rows[start:wire.ordinal]
        expected_fields = dict(scenario=name, limit_ms=limit, status=verdict.status,
                               within_limit=verdict.within_limit, launches=verdict.launches,
                               restarts=verdict.restarts, instances=list(verdict.instances),
                               scales=[list(s.as_integer_ratio()) for s in verdict.scales])
        for key, value in expected_fields.items():
            check(evidence[key] == value, f"recorded decision differs for {name}: {key}")
        check(verdict.status == case["expected_status"], f"unexpected contest verdict for {name}")
        wire_ns = sum(row["elapsed_ns"] for row in operations)
        check(type(evidence["elapsed_ns"]) is int and evidence["elapsed_ns"] >= wire_ns,
              "decision wall time omits a network request")
        probes = [r for r in operations if r["operation"] == "probes"]
        executions = [r for r in operations if r["operation"] == "execute"]
        stale = [r for r in operations if r["response_status"] == 412]
        check(verdict.launches == sum(r["response_status"] == 200 for r in executions), "wrong native launch count")

        if initial is None:
            initial = verdict.instances
            check([r["slot"] for r in probes] == list(range(5)) and not stale and verdict.restarts == 0,
                  "initial calibration did not use all five workers")
        elif name == protocol["replace_scenario"]:
            check(len(stale) == 1 and verdict.restarts == 1, "expected exactly one interrupted judgment")
            conflict, = stale
            slot = protocol["replace_slot"]
            replacement = verdict.instances[slot]
            check(conflict["operation"] == "execute" and conflict["slot"] == slot
                  and conflict["expected_instance"] == initial[slot]
                  and conflict["response_instance"] == replacement and replacement not in initial
                  and all(verdict.instances[i] == initial[i] for i in range(5) if i != slot),
                  "replacement changed the wrong worker identities")
            before = [r for r in executions if r["ordinal"] < conflict["ordinal"]]
            after = [r for r in executions if r["ordinal"] > conflict["ordinal"]]
            check(len(before) == protocol["replace_after_completed_votes"] and
                  all(r["response_status"] == 200 and r["response_instance"] == initial[r["slot"]] for r in before),
                  "replacement happened at a different voting boundary")
            check(len(probes) == 1 and probes[0]["ordinal"] > conflict["ordinal"] and probes[0]["slot"] == slot
                  and probes[0]["response_instance"] == replacement and after and probes[0]["ordinal"] < after[0]["ordinal"],
                  "changed slot was not recalibrated before the fresh decision")
            check(len(after) >= 6 and all(r["response_instance"] == verdict.instances[r["slot"]] for r in after),
                  "final vote was not collected on the replacement fleet")
        else:
            check(verdict.instances == tuple(replacement if i == protocol["replace_slot"] else old
                                             for i, old in enumerate(initial))
                  and not probes and not stale and verdict.restarts == 0, "unexpected fleet churn after replacement")
        scenarios.append(dict(**expected_fields, probe_batches=len(probes), http_calls=len(operations),
                              stale_requests=len(stale), elapsed_ns=evidence["elapsed_ns"], http_elapsed_ns=wire_ns))
    check(not wire.rows and replacement is not None, "incomplete replacement replay")
    return scenarios


def placements(services, manifest, protocol, scenarios):
    check(len(services) == 5, "expected five service receipts")
    ids, names, service_uids, revision_uids, epochs, origins = set(), set(), set(), set(), set(), set()
    for slot, service in enumerate(services):
        settings = service["settings"]
        check(service["slot"] == slot and service["deleted_http"] == 404 and service["public_invoker"] is False,
              "wrong slot, service permissions or missing deletion")
        check(settings["region"] == "asia-northeast3" and settings["concurrency"] == settings["max_instances"] == 1
              and settings["cpu"] in ("1", "1000m") and settings["gen2"] is True
              and settings["startup_cpu_boost"] is False, "unexpected deployment settings")
        for value, seen in ((service["name"], names), (service["service_uid"], service_uids), (service["origin"], origins)):
            check(isinstance(value, str) and value and value not in seen, "duplicate service identity")
            seen.add(value)
        revisions = service["revisions"]
        check(len(revisions) == (2 if slot == protocol["replace_slot"] else 1), "unexpected replacement count")
        for generation, revision in enumerate(revisions):
            check(revision["generation"] == generation and revision["service"] == service["name"]
                  and revision["instance"] == scenarios[0 if generation == 0 else -1]["instances"][slot]
                  and revision["pinned_cpu"] == min(revision["available_affinity"]) and revision["cpu_model"]
                  and revision["unauthenticated_status"] in (401, 403) and revision["deleted_http"] == 404,
                  "unverified service generation, epoch, CPU or deletion")
            for key in ("server_sha256", "runtime_sha256", "panel_sha256", "bootstrap_sha256"):
                check(revision[key] == manifest[key], f"unexpected commissioned {key}")
            for key, seen in (("revision", ids), ("revision_uid", revision_uids), ("instance", epochs)):
                check(revision[key] and revision[key] not in seen, "duplicate revision or process")
                seen.add(revision[key])


def replay(directory):
    manifest = json.loads((directory / "manifest.json").read_bytes())
    check(manifest["source_commit"] == FREEZE and manifest["server_sha256"] == SERVER_SHA
          and manifest["bootstrap_sha256"] == BOOTSTRAP_SHA == digest((HERE / "bootstrap.py").read_bytes()),
          "unexpected source, server or bootstrap")
    raw = gzip.decompress((directory / "streams.jsonl.gz").read_bytes())
    cases = (HERE / "protocol.json").read_bytes()
    decisions = (directory / "decisions.json").read_bytes()
    services = (directory / "services.json").read_bytes()
    for data, field in ((cases, "protocol"), (raw, "streams"), (decisions, "decisions"), (services, "services")):
        check(digest(data) == manifest[field + "_sha256"], f"different {field} digest")
    check(digest(cases) == PROTOCOL_SHA, "changed public protocol")
    protocol = json.loads(cases)
    check(protocol["reference_receipt_sha256"] == REFERENCE_RECEIPT and protocol["slots"] == 5,
          "wrong calibration or fleet size")
    prior = json.loads((HERE.parent / "cloud-run-global-probes/registration.json").read_bytes())
    check(manifest["image"] == prior["image"] and manifest["runtime_sha256"] == prior["runtime_bundle_sha256"]
          and manifest["panel_sha256"] == prior["payload_sha256"], "different probe runtime, panel or image")
    rows = [json.loads(line) for line in raw.splitlines()]
    scenarios = replay_wire(protocol, rows, json.loads(decisions))
    placements(json.loads(services), manifest, protocol, scenarios)
    counts = Counter(row["operation"] for row in rows)
    elapsed = {op: sum(r["elapsed_ns"] for r in rows if r["operation"] == op) for op in counts}
    check(counts["probes"] == 6, "expected five initial batches and one replacement batch")
    return dict(source_commit=manifest["source_commit"], protocol_sha256=PROTOCOL_SHA, scenarios=scenarios,
                operations=dict(counts), http_elapsed_ns=elapsed,
                mean_http_ns={op: elapsed[op] / counts[op] for op in counts},
                mean_judgment_ns=mean(r["elapsed_ns"] for r in scenarios),
                launches=sum(r["launches"] for r in scenarios), discarded_votes=protocol["replace_after_completed_votes"],
                boot_probe_executions=counts["probes"] * 24 * 3, deleted_services=5, deleted_revisions=6)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--evidence", type=Path, default=HERE / "evidence")
    cli.add_argument("--write", action="store_true")
    args = cli.parse_args()
    data = json.dumps(replay(args.evidence), indent=2, sort_keys=True) + "\n"
    results = HERE / "results.json"
    if args.write:
        results.write_text(data)
    elif results.read_text() != data:
        raise SystemExit("published replacement results differ from raw HTTP receipts")
    print("Verified all four live judgments, the in-flight replacement, calibration and cleanup.")
