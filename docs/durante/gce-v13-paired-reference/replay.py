"""Reconstruct the sealed HTTP panel, native reference calibration and every time-limit decision."""
import argparse
import base64
from collections import Counter, defaultdict
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import re
import runpy
from statistics import median
import sys
import tarfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "scripts"))
guest = runpy.run_path(str(HERE / "guest.py"))
prior = runpy.run_path(str(HERE.parent / "local-v13-contest-shadows/replay.py"))
require, sha, diagnostic = prior["require"], prior["digest"], prior["diagnostic"]
FREEZE = "e35a61a75a259c6f0da5f4c619808613dd5bd64c"
REG = "789799a5f3a40d4563be33939928c1c95073528d6800fc0c47c0a95e8449508b"
EXEC = re.compile(r"\[(\d+)\].*?sched_process_exec: filename=(.*?) pid=(\d+) old_pid=")


def read(path):
    return json.loads(path.read_bytes())


def registered():
    reg, plan = read(HERE / "registration.json"), read(HERE / "plan.json")
    files = reg["payload"]
    require(sha((HERE / "registration.json").read_bytes()) == REG and
            sha((HERE / "plan.json").read_bytes()) == files["plan.json"] and
            plan["protocol"] == read(HERE / "protocol.json"), "changed registration or protocol")
    sealed = read(HERE.parent / "gce-v13-judge-transfer/registration.json")
    require(plan["runtime"] == sealed["plan"]["arms"]["v13"] and files["bootstrap.sh"] == sealed["payload"]["pilot/guest.sh"]
            and files["runtime.squashfs"] == plan["runtime"]["image"].split(":")[1] and
            files["controller"] == plan["controller"] and reg["expected_rows"] == {".": 92}, "different runtime or schedule")
    for path in [HERE / "guest.py", HERE / "guest.sh", HERE.parents[2] / "scripts/verify_durante_observation.py"]:
        require(sha(path.read_bytes()) == files[path.name], "different guest collection code")
    with tarfile.open(HERE.parent / "local-v13-contest-shadows/evidence.tar.gz") as previous:
        for problem, group in plan["protocol"]["problems"].items():
            frozen = json.load(previous.extractfile(problem + "/frozen.json"))
            for solver in group["solvers"]:
                require(files["bin/" + solver] == plan["binaries"][solver] == frozen["cases"]["long-" + solver]["elf_sha256"],
                        "different original solver")
    return reg, plan


def check_trace(lines):
    execs = []
    for line in lines:
        match = EXEC.search(line)
        require(match is not None, "malformed kernel trace")
        cpu, path, pid = match.groups()
        role = Path(path).name
        if role in {"Main", "server", "drrun", "libdynamorio.so"}:
            require(int(cpu) == 1, "judge child left CPU 1")
            execs.append((role, path, pid))
    require([role for role, _, _ in execs] == ["server", "Main", "server", "drrun", "libdynamorio.so"] and
            execs[0][2] == execs[1][2] and execs[2][2] == execs[3][2] == execs[4][2] and
            execs[0][2] != execs[2][2] and execs[3][1] == "/opt/durante/dynamorio/bin64/drrun",
            "missing, repeated or misplaced native/shadow execution")


def optional_binaries(path, reg, plan):
    with path.open("rb") as stream:
        require(hashlib.file_digest(stream, "sha256").hexdigest() == reg["archive_sha256"], "different supplied payload")
    with tarfile.open(path) as archive:
        out = {}
        for name, data_hash in plan["binaries"].items():
            data = archive.extractfile("bin/" + name).read()
            require(sha(data) == data_hash, "different ELF in supplied payload")
            out[name] = base64.b64encode(data).decode()
    return out


def check_request(row, data, binaries):
    _, _, problem, _, solver, _ = row["cell"]
    require(re.fullmatch("[0-9a-f]{64}", row["request_sha256"]), "invalid request identity")
    if binaries is None:
        return
    req = dict(problem_id="registered-" + problem, lang="CPP20",
               binaries=[dict(name="Main", mode="exec", data_b64=binaries[solver])],
               stdin=data["stdin"], expected_stdout=data["expected_stdout"], emit_logs=True,
               limits=dict(time_ms=row["limit_ms"], wall_time_ms=60000, memory_mb=768, output_bytes=8 << 20),
               work_measurement_shadow=True,
               work_measurement_limits=dict(cpu_time_ms=120000, wall_time_ms=170000, memory_mb=1024))
    require(sha(json.dumps(req).encode()) == row["request_sha256"], "different submitted request")


def read_boot(phase, host, plan, reg, binaries, *, evidence=HERE / "evidence", registration_commit=FREEZE):
    path = evidence / (phase + ".tar.gz")
    require(host["raw_sha256"] == sha(path.read_bytes()) and host["exit"] == 0 and
            host["registration_commit"] == registration_commit and host["archive_sha256"] == reg["archive_sha256"],
            "different registered evidence")
    plat, clean = host["platform"], host["cleanup"]
    require(plat["cpu_platform"] == "AMD Milan" and plat["machine_type"] == "n2d-standard-4" and
            plat["threads_per_core"] == 1 and not plat["external_ip"] and not plat["service_account"] and
            plat["disk_auto_delete"] and clean["instance_http"] == clean["boot_disk_http"] == 404 and
            clean["key_removed"], "different GCE setup or incomplete teardown")
    with tarfile.open(path) as archive:
        platform = json.load(archive.extractfile("output/platform.json"))
        rows = list(map(json.loads, archive.extractfile("output/trials.jsonl")))
        trace = list(map(json.loads, archive.extractfile("output/exec-trace.txt")))
    require(platform["phase"] == phase and platform["cpus"] == [1] and platform["siblings"] == platform["cpuset"] == "1"
            and platform["boot_sha256"] == host["boot_sha256"] and platform["plan_sha256"] == reg["payload"]["plan.json"]
            and len(rows) == len(trace) == reg["expected_rows"]["."], "incorrect guest placement or row count")
    samples = defaultdict(list)
    for i, (cell, row, events) in enumerate(zip(guest["schedule"](plan, phase), rows, trace, strict=True)):
        stage, rep, problem, size, solver, factor = cell
        require(row["index"] == i == events[0] and tuple(row["cell"]) == cell, "changed run order")
        check_trace(events[1])
        group = plan["protocol"]["problems"][problem]
        key = (problem, size)
        reference = samples[key, group["solvers"][0], "before", "ample"]
        limit = guest["deadline"](factor, [r["native_ns"] for r in reference], plan["protocol"]["ample_ms"])
        require(row["limit_ms"] == limit, "incorrect nominal deadline")
        data = plan["inputs"][problem][str(size)]
        check_request(row, data, binaries)
        r = row["receipt"]
        time_ns, ac = r["cpu_time_ns"], r["status"] == prior["AC"]
        require(type(time_ns) is int and time_ns > 0 and not r.get("cpu_time_sampling") and not r.get("cpu_normalization"),
                "unexpected CPU accounting")
        if ac:
            require(r["verdict_source"] == "stdout" and row["stdout"] == data["expected_stdout"] and
                    r["exit_code"] == 0, "incorrect native completion")
        else:
            require(r["status"] == prior["TLE"] and r["verdict_source"] in
                    {"cpu_time", "cpu_time_final", "cpu_time_cgroup", "cpu_time_cgroup_final"}
                    and time_ns > limit * 1_000_000, "unexpected native stop")
        require(ac or factor != "ample", "ample native control censored")
        estimate, _ = diagnostic(r, limit, plan["runtime"])
        record = r["work_measurement_shadow"]["response"]["work_measurement_execution"]["time_estimate"]
        require((record["instruction_ns_numerator"], record["rep_byte_ns_numerator"], record["ns_denominator"])
                == (1139371945900000, 1139371945900000, 4752214584908649) and
                record["cpuid_profile"] == "x86-64-v2" and record["model_id"] == "pinned-judge-absolute-work",
                "clock differs from sealed v13")
        samples[key, solver, stage, factor].append(dict(native_ns=time_ns, estimate_ns=estimate, native_ac=ac))
    steal = int(platform["after"].split()[8]) - int(platform["before"].split()[8])
    return samples, steal


def outcome(truth, predictions):
    if len(set(truth)) != 1:
        return "native_mixed"
    if len(set(predictions)) != 1:
        return "prediction_mixed"
    if truth[0] == predictions[0]:
        return "correct"
    return "false_accept" if predictions[0] else "false_timeout"


def evaluate(plan, samples):
    groups, errors, counts, regressions = {}, defaultdict(list), defaultdict(Counter), []
    for problem, size in guest["cases"](plan):
        key = (problem, size)
        ref, *solvers = plan["protocol"]["problems"][problem]["solvers"]
        before, after = [samples[key, ref, stage, "ample"] for stage in ("before", "after")]
        native = median(r["native_ns"] for r in before)
        estimate = median(r["estimate_ns"] for r in before)
        calibration = Fraction(native, estimate)
        scales = {"v13": Fraction(1), "anchored": calibration}
        group = dict(calibration=str(calibration), reference_before=before, reference_after=after, cases={})
        for solver in solvers:
            ample = samples[key, solver, "alternatives", "ample"]
            native_median = median(r["native_ns"] for r in ample)
            raw_median = median(r["estimate_ns"] for r in ample)
            solver_result = dict(ample_native_ns=native_median, ample_estimate_ns=raw_median, errors={}, limits={})
            for model, scale in scales.items():
                err = raw_median * scale / native_median - 1
                solver_result["errors"][model] = str(err)
                errors[model].append(abs(err))
            for factor in plan["protocol"]["factors"]:
                bounded = samples[key, solver, "alternatives", factor]
                limit = guest["deadline"](factor, [r["native_ns"] for r in before], plan["protocol"]["ample_ms"])
                truth = [r["native_ac"] for r in bounded]
                results, predictions = {}, {}
                for model, scale in scales.items():
                    pred = [r["estimate_ns"] * scale <= limit * 1_000_000 for r in bounded]
                    predictions[model] = pred
                    results[model] = outcome(truth, pred)
                    counts[model][results[model]] += 1
                if len(set(truth)) == 1 and any(raw == actual and adjusted != actual
                                                for actual, raw, adjusted in zip(
                                                    truth, predictions["v13"], predictions["anchored"], strict=True)):
                    regressions.append([problem, size, solver, factor])
                solver_result["limits"][factor] = dict(limit_ms=limit, native_accepts=sum(truth), outcomes=results)
            group["cases"][solver] = solver_result
        groups[f"{problem}/{size}"] = group
    medians = {m: median(values) for m, values in errors.items()}
    by_size = {}
    for size in plan["protocol"]["sizes"]:
        group_cases = [c for problem in plan["protocol"]["problems"]
                       for c in groups[f"{problem}/{size}"]["cases"].values()]
        by_size[str(size)] = {m: str(median(abs(Fraction(c["errors"][m])) for c in group_cases)) for m in medians}
    return dict(groups=groups, counts=counts, median_absolute_relative_error={m:str(v) for m,v in medians.items()},
                by_size=by_size, new_incorrect_cells=regressions,
                passes=medians["anchored"] < medians["v13"] and not regressions)


def replay(payload=None):
    reg, plan = registered()
    binaries = optional_binaries(payload, reg, plan) if payload else None
    cloud = read(HERE / "evidence/infrastructure.json")
    phases = plan["protocol"]["phases"]
    require(set(cloud) == set(phases), "missing completed guest")
    excluded = read(HERE / "evidence/incomplete-transfer.json")
    clean = excluded["cleanup"]
    require(excluded["phase"] == "primary" and excluded["guest_exit"] == 0 and excluded["collector_exit"] != 0 and
            excluded["registration_commit"] == FREEZE and excluded["archive_sha256"] == reg["archive_sha256"] and
            clean["instance_http"] == clean["boot_disk_http"] == 404 and clean["key_removed"],
            "invalid excluded attempt or incomplete cleanup")
    attempts = [*cloud.values(), excluded]
    require(all(len({a[k] for a in attempts}) == len(attempts) for k in
                ("boot_sha256", "instance_id", "boot_disk_id")), "guests must be independent")
    boots = {}
    for phase in phases:
        samples, steal = read_boot(phase, cloud[phase], plan, reg, binaries)
        boots[phase] = dict(**evaluate(plan, samples), steal_ticks=steal)
    return dict(boots=boots, passes_both=all(b["passes"] for b in boots.values()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--payload", type=Path, help="also reconstruct each HTTP request from the registered submission ELFs")
    args = parser.parse_args()
    result = replay(args.payload)
    if args.verify:
        require(result == read(HERE / "results.json"), "different published reference calibration results")
        print("Verified 184 HTTP requests, two guests, eight reference calibrations and every bounded verdict.")
    else:
        print(json.dumps(result, indent=2))
