"""Replay real v13 public responses at a native-reference-derived 2× deadline."""
import argparse
from collections import Counter
from fractions import Fraction
import json
from pathlib import Path
import runpy
from statistics import median
import tarfile

HERE = Path(__file__).resolve().parent
paired = runpy.run_path(str(HERE.parent / "gce-v13-paired-reference/replay.py"))
read, sha, require = paired["read"], paired["sha"], paired["require"]
AC, TLE = paired["prior"]["AC"], paired["prior"]["TLE"]
FREEZE = "1c1ec83409d5d725510e1685985ef2e9e9d6e6d5"
REGISTRATION = "186710887735396803e050c6f47c969cada5ecf478fd6a867c66a61ceee26a82"


def limits(values):
    return [min(values), max(values)]


def adjusted(estimate, native_reference, shadow_reference, limit_ms):
    ns = Fraction(estimate * native_reference, shadow_reference)
    return ns, AC if ns <= limit_ms * 1_000_000 else TLE


def evaluate(rows):
    initial = [r for r in rows if r["stage"] == "before"]
    after = [r for r in rows if r["stage"] == "after"]
    ample = [r for r in rows if r["stage"] == "alternatives" and r["factor"] == "ample"]
    bounded = [r for r in rows if r["factor"] == "2"]
    require((len(initial), len(after), len(ample), len(bounded)) == (5, 3, 5, 5), "incomplete phase")
    native_ref = median(r["native_ns"] for r in initial)
    shadow_ref = median(r["estimate_ns"] for r in initial)
    limit = paired["guest"]["deadline"]("2", [r["native_ns"] for r in initial], 3000)
    predictions = [adjusted(r["estimate_ns"], native_ref, shadow_ref, limit) for r in bounded]
    counts = {key: dict(Counter(r[key] for r in bounded)) for key in ("native", "source", "raw")}
    counts["adjusted"] = dict(Counter(verdict for _, verdict in predictions))
    return dict(initial_reference_native_ns=[r["native_ns"] for r in initial],
                initial_reference_basic_ns=[r["estimate_ns"] for r in initial],
                after_reference_native_ns=[r["native_ns"] for r in after],
                initial_native_median_ns=native_ref, initial_basic_median_ns=shadow_ref,
                ample_alternative_native_ns=[r["native_ns"] for r in ample],
                limit_ms=limit, bounded_basic_range_ns=limits([r["estimate_ns"] for r in bounded]),
                bounded_adjusted_range_ns=[str(v) for v in limits([ns for ns, _ in predictions])],
                verdict_counts=counts, confirmed=counts["native"] == {TLE: 5} and counts["adjusted"] == {AC: 5})


def read_boot(phase, cloud, plan, reg, binaries):
    data = HERE / "evidence" / (phase + ".tar.gz")
    platform, cleanup = cloud["platform"], cloud["cleanup"]
    require(sha(data.read_bytes()) == cloud["raw_sha256"] and cloud["exit"] == 0 and
            cloud["archive_sha256"] == reg["archive_sha256"] and cloud["base_archive_sha256"] == reg["base_archive_sha256"]
            and cloud["registration_commit"] == FREEZE, "different evidence or input registration")
    require(platform["cpu_platform"] == "AMD Milan" and platform["machine_type"] == "n2d-standard-4" and
            platform["threads_per_core"] == 1 and not platform["external_ip"] and not platform["service_account"]
            and platform["disk_auto_delete"] and cleanup["key_removed"] and
            cleanup["instance_http"] == cleanup["boot_disk_http"] == 404, "invalid guest or teardown")
    with tarfile.open(data) as archive:
        host = json.load(archive.extractfile("output/platform.json"))
        rows = list(map(json.loads, archive.extractfile("output/trials.jsonl")))
        traces = list(map(json.loads, archive.extractfile("output/exec-trace.txt")))
    require(host["phase"] == phase and host["boot_sha256"] == cloud["boot_sha256"] and host["cpus"] == [1]
            and host["siblings"] == host["cpuset"] == "1" and host["plan_sha256"] == reg["payload"]["plan.json"]
            and len(rows) == reg["expected_rows"]["."], "incorrect guest placement, plan or request count")
    before, verified = [], []
    for index, (cell, row, trace) in enumerate(zip(paired["guest"]["schedule"](plan, phase), rows, traces, strict=True)):
        stage, _, problem, size, _, factor = cell
        require(index == row["index"] == trace[0] and cell == tuple(row["cell"]), "incorrect request order")
        paired["check_trace"](trace[1])
        limit = paired["guest"]["deadline"](factor, before, plan["protocol"]["ample_ms"])
        require(row["limit_ms"] == limit, "incorrect HTTP limit")
        expected = plan["inputs"][problem][str(size)]
        paired["check_request"](row, expected, binaries)
        receipt = row["receipt"]
        status, source, ns = receipt["status"], receipt["verdict_source"], receipt["cpu_time_ns"]
        require(type(ns) is int and ns > 0 and not receipt.get("cpu_normalization") and
                not receipt.get("cpu_time_sampling"), "unexpected native time source")
        if status == AC:
            require(source == "stdout" and receipt["exit_code"] == 0 and row["stdout"] == expected["expected_stdout"],
                    "invalid native completion")
        else:
            require(factor == "2" and status == TLE and ns > limit * 1_000_000 and
                    source in {"cpu_time", "cpu_time_final", "cpu_time_cgroup", "cpu_time_cgroup_final"},
                    "unexpected or non-CPU timeout")
        score, raw = paired["diagnostic"](receipt, limit, plan["runtime"])
        clock = receipt["work_measurement_shadow"]["response"]["work_measurement_execution"]["time_estimate"]
        require([clock[k] for k in ("model_id", "cpuid_profile", "instruction_ns_numerator",
                                    "rep_byte_ns_numerator", "ns_denominator")] ==
                ["pinned-judge-absolute-work", "x86-64-v2", 1139371945900000, 1139371945900000, 4752214584908649],
                "different basic v13 clock")
        if stage == "before":
            before.append(ns)
        verified.append(dict(stage=stage, factor=factor, native=status, source=source, native_ns=ns,
                             estimate_ns=score, raw=raw))
    tick = lambda t: int(host[t].split()[8])
    return dict(**evaluate(verified), steal_ticks=tick("after") - tick("before"))


def replay(payload=None):
    reg, plan = read(HERE / "registration.json"), read(HERE / "plan.json")
    base = read(HERE.parent / "gce-v13-paired-reference/registration.json")
    require(sha((HERE / "registration.json").read_bytes()) == REGISTRATION and
            sha((HERE / "plan.json").read_bytes()) == reg["payload"]["plan.json"] and
            plan["protocol"] == read(HERE / "protocol.json") and reg["base_archive_sha256"] == base["archive_sha256"]
            and all(base["payload"][k] == v for k, v in reg["base_files"].items()) and
            reg["expected_rows"] == {".": 18}, "different registered runtime, overlay or schedule")
    binaries = paired["optional_binaries"](payload, reg, plan) if payload else None
    hosts = read(HERE / "evidence/infrastructure.json")
    require(set(hosts) == {"primary", "repeat"} and all(hosts["primary"][k] != hosts["repeat"][k] for k in
            ("boot_sha256", "instance_id", "boot_disk_id")), "guests must be independent")
    boots = {phase: read_boot(phase, hosts[phase], plan, reg, binaries) for phase in plan["protocol"]["phases"]}
    return dict(boots=boots, confirmed_on_both=all(boot["confirmed"] for boot in boots.values()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--payload", type=Path, help="reconstruct request hashes using both exact submission ELFs")
    args = parser.parse_args()
    result = replay(args.payload)
    if args.verify:
        require(result == read(HERE / "results.json"), "different published cutoff results")
        print("Verified 36 HTTP receipts, CPU traces and both native-reference cutoffs.")
    else:
        print(json.dumps(result, indent=2))
