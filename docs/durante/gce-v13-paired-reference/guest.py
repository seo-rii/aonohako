"""Collect sealed v13 public shadow requests in the CPU-pinned pilot scope."""
import argparse
import base64
import hashlib
import json
import os
from fractions import Fraction
from pathlib import Path
from statistics import median

import verify_durante_observation as api

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "output"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def cases(plan):
    return [(problem, size) for problem in plan["protocol"]["problems"] for size in plan["protocol"]["sizes"]]


def schedule(plan, phase):
    groups = cases(plan)
    if phase == "repeat":
        groups.reverse()
    protocol = plan["protocol"]
    for stage in ["before", "alternatives", "after"]:
        if stage == "alternatives":
            cells = [(p, n, solver, factor) for p, n in groups for solver in protocol["problems"][p]["solvers"][1:]
                     for factor in ["ample", *protocol["factors"]]]
            if phase == "repeat":
                cells.reverse()
            for rep in range(protocol["alternative_repeats"]):
                order = cells[rep:] + cells[:rep]
                for p, n, solver, factor in order[::1 if rep % 2 == 0 else -1]:
                    yield stage, rep, p, n, solver, factor
        else:
            for rep in range(protocol["reference_repeats_" + stage]):
                forward = (rep % 2 == 0) == (stage == "before")
                for p, n in groups[::1 if forward else -1]:
                    yield stage, rep, p, n, protocol["problems"][p]["solvers"][0], "ample"


def deadline(factor, reference_times, ample_ms):
    if factor == "ample":
        return ample_ms
    ns = Fraction(median(reference_times)) * Fraction(factor)
    return -(-ns.numerator // (ns.denominator * 1_000_000))


def cpu_ticks():
    return next(row for row in Path("/proc/stat").read_text().splitlines() if row.startswith("cpu1 "))


def main(args):
    plan = json.loads(args.frozen.read_bytes())
    runtime = plan["runtime"]
    for name, digest in runtime["files"].items():
        api.require(sha((Path("/opt/durante") / name).read_bytes()) == digest, "sealed file changed")
    api.require(sha((ROOT / "controller").read_bytes()) == plan["controller"], "different public controller")
    api.require(sha((ROOT / "runtime.squashfs").read_bytes()) == runtime["image"].split(":")[1], "different image")
    cgroup = Path("/sys/fs/cgroup") / Path("/proc/self/cgroup").read_text().strip().split("::")[-1].lstrip("/")
    boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    host = dict(phase=args.phase, boot_sha256=sha(boot.encode()), cpus=sorted(os.sched_getaffinity(0)),
                cpuset=(cgroup / "cpuset.cpus.effective").read_text().strip(),
                siblings=Path("/sys/devices/system/cpu/cpu1/topology/thread_siblings_list").read_text().strip(),
                before=cpu_ticks(), plan_sha256=sha(args.frozen.read_bytes()))
    api.require(host["cpus"] == [1] and host["cpuset"] == host["siblings"] == "1", "incorrect CPU placement")
    operator = json.loads((ROOT / "operator.json").read_bytes())
    public = dict(operator, AONOHAKO_DURANTE_JUDGE_AUTO="on",
                  AONOHAKO_DURANTE_JUDGE_CASES=json.dumps({"schema": 2, "cases": []}))
    # Use the bootstrap's executable tmpfs. Create the work roots with worker-accessible permissions.
    for name, env in [("worker", operator), ("public", public)]:
        root = args.work_root / name
        root.mkdir(mode=0o755)
        env["AONOHAKO_WORK_ROOT"] = str(root)
    settings = dict(runtime_image=runtime["image"], latency_bound=False)
    embedded = argparse.Namespace(server="/opt/durante/server", **settings)
    controller = argparse.Namespace(server=str(ROOT / "controller"), **settings)
    artifacts = {}
    for problem, info in plan["protocol"]["problems"].items():
        for solver in info["solvers"]:
            binary = (ROOT / "bin" / solver).read_bytes()
            api.require(sha(binary) == plan["binaries"][solver], "different ELF")
            artifacts[solver] = {"name": "Main", "mode": "exec", "data_b64": base64.b64encode(binary).decode()}
    before = {key: [] for key in cases(plan)}
    OUT.mkdir()
    with api.server(embedded, 18511, False, operator_env=operator, umask=0o022) as worker, \
         api.server(controller, 18512, False, remote=worker, operator_env=public, umask=0o022) as endpoint, \
         (OUT / "trials.jsonl").open("x") as observations, (OUT / "exec-trace.txt").open("x") as traces:
        for i, cell in enumerate(schedule(plan, args.phase)):
            stage, rep, problem, size, solver, factor = cell
            limit = deadline(factor, before[problem, size], plan["protocol"]["ample_ms"])
            data = plan["inputs"][problem][str(size)]
            payload = dict(problem_id="registered-" + problem, lang="CPP20", binaries=[artifacts[solver]],
                           stdin=data["stdin"], expected_stdout=data["expected_stdout"], emit_logs=True,
                           limits=dict(time_ms=limit, wall_time_ms=60000, memory_mb=768, output_bytes=8 << 20),
                           work_measurement_shadow=True,
                           work_measurement_limits=dict(cpu_time_ms=120000, wall_time_ms=170000, memory_mb=1024))
            (args.trace_dir / "trace").write_text("\n")
            receipt, stdout = api.post(endpoint, "/execute", payload, timeout=200)
            trace = [s for s in (args.trace_dir / "trace").read_text().splitlines() if "sched_process_exec:" in s]
            traces.write(json.dumps([i, trace]) + "\n")
            row = dict(index=i, cell=cell, limit_ms=limit, request_sha256=sha(json.dumps(payload).encode()),
                       stdout=stdout, receipt=receipt)
            observations.write(json.dumps(row, separators=(",", ":")) + "\n")
            observations.flush()
            if stage == "before":
                api.require(receipt["status"] == "Accepted" and stdout == data["expected_stdout"] and
                            receipt["cpu_time_ns"] > 0, "native calibration reference did not complete")
                before[problem, size].append(receipt["cpu_time_ns"])
    host["after"] = cpu_ticks()
    (OUT / "platform.json").write_text(json.dumps(host) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=["primary", "repeat"])
    for name in ["work-root", "trace-dir", "frozen"]:
        parser.add_argument("--" + name, type=Path, required=True)
    main(parser.parse_args())
