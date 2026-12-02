"""Reproduce two live calibrated durations from their bounded native HTTP receipts."""
import base64
from collections import Counter
from fractions import Fraction
import gzip
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from io import BytesIO
import json
from pathlib import Path
from statistics import median
import sys
import tarfile

HERE = Path(__file__).resolve().parent
DOCS = HERE.parent
PRIOR = DOCS / "cloud-run-live-quorum"
sys.path.insert(0, str(PRIOR))
from pinned_comparison import SOLVERS, pinned_samples
from replay import require

# The replacement trial's wire adapter checks requests against the recorded
# method, route, slot, process, native limit and request-body hash.
spec = spec_from_file_location("replacement_wire", DOCS / "cloud-run-clock-replacement/replay.py")
wire_module = module_from_spec(spec)
spec.loader.exec_module(wire_module)
from aonohako.fleet import FleetClock
from aonohako.http_fleet import HTTPWorker, _terminal, fixed_reference


def load(name):
    return json.loads((HERE / name).read_bytes())


def request(case, stdin, artifact):
    require(sha256(stdin.encode()).hexdigest() == case["input_sha256"]
            and sha256(artifact).hexdigest() == case["program_sha256"], "different submitted binary or input")
    body = dict(lang=case["language"], problem_id=case["problem"], stdin=stdin, expected_stdout=case["expected_stdout"],
                emit_logs=True, binaries=[dict(name="Main", mode="exec", data_b64=base64.b64encode(artifact).decode())],
                limits=dict(time_ms=2000, memory_mb=768, wall_time_ms=5000))
    encoded = json.dumps(body, sort_keys=True, separators=(",", ":")).encode()
    require(sha256(encoded).hexdigest() == case["body_sha256"], "different original submission")
    return body


def replay():
    manifest = load("evidence/manifest.json")
    require(set(manifest["sha256"]) == {"protocol.json", "enrollment.json", "cleanup.json", "decisions.json",
                                         "http.jsonl.gz"}, "incomplete evidence file list")
    for path, digest in manifest["sha256"].items():
        require(sha256((HERE / "evidence" / path).read_bytes()).hexdigest() == digest, "evidence digest mismatch")
    protocol = load("evidence/protocol.json")
    require(protocol["source"] == manifest["source"] and protocol["source"] == "1f2a808c0e9ffcac93d2bd49db0ab64110c6aae0"
            and protocol["bootstrap"] == wire_module.BOOTSTRAP_SHA, "different collection code")
    registr = json.loads((PRIOR / "registration.json").read_bytes())
    enrolled = {r["solver"]: r for r in registr["cases"] if r["solver"] in SOLVERS}
    require(protocol["image"] == registr["image"] and protocol["files"]["server"]["sha256"] == wire_module.SERVER_SHA
            and protocol["files"]["panel"]["sha256"] == registr["probe_payload_sha256"]
            and protocol["files"]["runtime"]["sha256"] == registr["runtime_bundle_sha256"], "different worker inputs")
    samples = pinned_samples(registr, enrolled)
    placements, cleanup = load("evidence/enrollment.json"), load("evidence/cleanup.json")
    require(len(placements) == len(cleanup) == 5 and len({r["url"] for r in placements}) == 5, "wrong fleet size")
    epochs = []
    for i, (worker, removed) in enumerate(zip(placements, cleanup, strict=True)):
        install = worker["install"]
        require(worker["slot"] == removed["slot"] == i and worker["service"] == removed["name"] == install["service"]
                and worker["uid"] == removed["uid"] and removed["deleted_http"] == 404
                and worker["unauthenticated_status"] in (401, 403) and len(removed["revisions"]) == 1,
                "wrong identity, access or deletion")
        revision, = removed["revisions"]
        require(revision["deleted_http"] == 404 and worker["revisions"] == [
            {"name": revision["name"], "uid": revision["uid"]}] and revision["name"].endswith("/" + install["revision"])
            and install["pinned_cpu"] == min(install["available_affinity"]) and install["work_root_bytes"] == 256 << 20,
            "wrong generation or CPU affinity")
        for name in ("server", "runtime", "panel"):
            require(install[name + "_sha256"] == protocol["files"][name]["sha256"], "payload mismatch")
        epochs.append(worker["instance"])
    require(len(set(epochs)) == 5, "duplicate worker process")
    with gzip.open(HERE / "evidence/http.jsonl.gz", "rt") as f:
        rows = [json.loads(line) for line in f]
    wire = wire_module.Wire(rows)
    workers = []
    for i, info in enumerate(placements):
        worker = HTTPWorker(info["url"], dict)
        worker.opener = wire_module.SlotOpener(i, wire)
        workers.append(worker)
    clock = FleetClock(fixed_reference(), workers)
    result = []
    with tarfile.open(PRIOR / "target-artifacts.tar.xz") as archive:
        for solver, registered, observed in zip(SOLVERS, protocol["cases"], load("evidence/decisions.json"), strict=True):
            case = enrolled[solver]
            require(case["case"] == registered["case"] == observed["case"], "different experiment order")
            body = request(case, registered["stdin"], archive.extractfile(case["program_sha256"]).read())
            wire.scenario = case["case"]
            before = wire.ordinal
            verdict = clock.judge(body, 2000, report_time=True)
            estimate = verdict.reference_cpu_ns
            require(verdict.status == observed["status"] == ("Accepted" if case["correct"] else "Wrong Answer")
                    and verdict.restarts == observed["restarts"] == 0 and list(verdict.instances) == epochs == observed["instances"]
                    and verdict.launches == observed["launches"] == 15 and estimate == Fraction(*observed["reference_cpu_ns"]),
                    "unreproducible native judgment")
            elapsed = observed["elapsed_ns"]
            require(elapsed >= sum(row["elapsed_ns"] for row in rows[before:wire.ordinal]), "missing HTTP wall time")
            cpu = {boot: median(times) for boot, times in samples[solver].items()}
            per_worker = []
            for slot, scale in enumerate(verdict.scales):
                executed = [r for r in rows[before:wire.ordinal] if r["slot"] == slot and r["operation"] == "execute"]
                times = [_terminal(BytesIO(r["response_body"].encode()))["cpu_time_ns"] for r in executed]
                require(len(times) == 3 and all(t > 0 for t in times), "incomplete worker median")
                per_worker.append(dict(slot=slot, cpu_model=placements[slot]["install"]["cpu_model"],
                                       raw_cpu_ns=times, scale=scale.as_integer_ratio(),
                                       scaled_ns=(scale * median(times)).as_integer_ratio()))
            require(median(Fraction(*r["scaled_ns"]) for r in per_worker) == estimate, "different recorded median")
            result.append(dict(workers=per_worker, case=case["case"], status=verdict.status, elapsed_ns=elapsed,
                               reference_cpu_ns=estimate.as_integer_ratio(), pinned_median_ns=cpu,
                               relative_error={b: float(estimate / t - 1) for b, t in cpu.items()},
                               within_30={b: abs(estimate / t - 1) <= Fraction(3, 10) for b, t in cpu.items()}))
    operations = Counter(row["operation"] for row in rows)
    require(not wire.rows and operations == {"identity": 20, "probes": 5, "execute": 30}, "wrong HTTP schedule")
    return dict(cases=result, http_calls=dict(operations), probe_executions=360, native_executions=30,
                deleted_services=len(cleanup), deleted_revisions=sum(len(r["revisions"]) for r in cleanup))


if __name__ == "__main__":
    actual = json.dumps(replay(), indent=2, sort_keys=True) + "\n"
    if sys.argv[1:] == ["--write"]:
        (HERE / "results.json").write_text(actual)
    elif sys.argv[1:] or actual != (HERE / "results.json").read_text():
        raise SystemExit("published numerical judgments differ")
    print("Replayed both live CPU estimates and verified both pinned reference comparisons.")
