"""Compare the two identical inversion submissions with independent pinned Milan native receipts."""
from fractions import Fraction
import json
from statistics import median
import tarfile

from replay import HERE, read, file_hash, replay, require

OLD = HERE.parent / "gce-v13-inversions-203"
SOLVERS = ("radix", "radix-ties")
LIMIT_MS = 80


def pinned_samples(registration, live_cases):
    spec = read(OLD / "protocol.json")
    old_reg = read(OLD / "registration.json")
    infra_path = OLD / "evidence/infrastructure.json"
    require(file_hash(OLD / "registration.json") ==
            "19a4cb21cd7f22f29620d60a5314c883d26639d6361091be1147ae5a705a5d60", "old registration changed")
    require(file_hash(OLD / "protocol.json") ==
            "262a6d8e2006ee77f1a987ae81e159c51363cb4e9e5e1013170f000ca206801d", "old protocol changed")
    require(file_hash(infra_path) ==
            "4671ea1e236325e8e0ca3f1bad5330f5e9e195a93c3e3e6653099509b7266f2b", "old receipts changed")
    require(registration["worker_sha256"] == old_reg["payload"]["controller"], "different worker")
    for solver, live in live_cases.items():
        enrolled = spec["novel"][solver]
        require(live["language"] == "CPP20" and live["input_sha256"] == spec["original_input_sha256"]
                and live["program_sha256"] == enrolled["binary_sha256"] == old_reg["payload"]["bin/" + solver]
                and live["solver_stdout"] == enrolled["stdout"], "different registered solver or input")
    evidence = read(infra_path)
    published = read(OLD / "results.json")["boots"]
    require(evidence["primary"]["instance_id"] != evidence["repeat"]["instance_id"]
            and evidence["primary"]["boot_sha256"] != evidence["repeat"]["boot_sha256"], "reused boot")
    by_solver = {name: {} for name in SOLVERS}
    for boot in ("primary", "repeat"):
        receipt = evidence[boot]
        platform = receipt["platform"]
        archive = OLD / "evidence" / (boot + ".tar.gz")
        require(platform["cpu_platform"] == "AMD Milan" and platform["threads_per_core"] == 1
                and file_hash(archive) == receipt["raw_sha256"], "different CPU or archive")
        with tarfile.open(archive) as raw:
            host = json.load(raw.extractfile("output/platform.json"))
            require(host["phase"] == boot and host["boot_sha256"] == receipt["boot_sha256"]
                    and host["affinity"] == [1] and host["cpuset"] == host["siblings"] == "1"
                    and host["controller_sha256"] == registration["worker_sha256"], "different pinned worker")
            rows = list(map(json.loads, raw.extractfile("output/trials.jsonl")))
        for solver in SOLVERS:
            cell = [spec["case"], solver, spec["ample_ms"], "off-limit"]
            body = old_reg["request_sha256"][json.dumps(cell, separators=(",", ":"))]
            samples = sorted((r for r in rows if r["cell"] == cell and r["arm"] == "native"), key=lambda r: r["rep"])
            require([r["rep"] for r in samples] == [0, 1, 2], "missing ample repetition")
            times = []
            live = live_cases[solver]
            for r in samples:
                observed = r["result"]
                require(r["endpoint"] == "native" and r["request_sha256"] == body
                        and r["stdout"] == live["solver_stdout"] and observed.get("stdout", r["stdout"]) == r["stdout"]
                        and observed["status"] == ("Accepted" if live["correct"] else "Wrong Answer")
                        and observed["exit_code"] == 0 and observed["cpu_accounting"]["selected_source"] == "wait_rusage"
                        and type(observed["cpu_time_ns"]) is int and observed["cpu_time_ns"] > 0,
                        "incomplete native execution")
                times.append(observed["cpu_time_ns"])
            require(times == published[boot]["ample_native_cpu_ns"][solver]["native"], "old study replay differs")
            by_solver[solver][boot] = times
    return by_solver


def compare():
    registration = read(HERE / "registration.json")
    rows = {r["solver"]: r for r in registration["cases"] if r["solver"] in SOLVERS}
    require(set(rows) == set(SOLVERS), "missing shared solver")
    samples = pinned_samples(registration, rows)
    result = replay(HERE / "evidence")
    published = json.dumps(result, indent=2, sort_keys=True) + "\n"
    require(published == (HERE / "results.json").read_text(), "live quorum replay differs")
    comparison = []
    for solver, row in rows.items():
        decision, = [d for d in result["decisions"] if d["case"] == row["case"] and d["limit_ms"] == LIMIT_MS]
        estimate = Fraction(*decision["ample_estimate_ns"])
        medians = {boot: median(times) for boot, times in samples[solver].items()}
        comparison.append(dict(case=row["case"], limit_ms=LIMIT_MS,
                               predicted_ms=float(estimate / 1_000_000),
                               pinned_native_median_ms={b: ns / 1_000_000 for b, ns in medians.items()},
                               pinned_within_limit={b: ns <= LIMIT_MS * 1_000_000 for b, ns in medians.items()},
                               predicted_within_limit=estimate <= LIMIT_MS * 1_000_000,
                               live_within_limit=decision["within_limit"], live_status=decision["status"]))
    return comparison


if __name__ == "__main__":
    print(json.dumps(compare(), indent=2))
