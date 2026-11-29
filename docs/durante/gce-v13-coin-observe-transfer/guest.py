"""Run the remote native-only and secondary observation services on the same isolated CPU."""
import argparse
import base64
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import time

import verify_durante_observation as api
from observe_panel import environment, request, schedule

ROOT = Path(__file__).resolve().parent


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main(args):
    plan = json.loads(args.frozen.read_bytes())
    image = plan["runtime"]["image"]
    runtime = Path("/opt/durante")
    identities = {n: digest(runtime / n) for n in plan["runtime"]["files"]}
    assert identities == plan["runtime"]["files"]
    assert digest(ROOT / "controller") == plan["controller_sha256"] and digest(ROOT / "runtime.squashfs") == image.split(":")[1]
    cg = Path("/sys/fs/cgroup") / Path("/proc/self/cgroup").read_text().strip().split("::")[-1].lstrip("/")
    host = dict(phase=args.phase, boot_sha256=hashlib.sha256(Path("/proc/sys/kernel/random/boot_id").read_text().strip().encode()).hexdigest(),
                affinity=sorted(os.sched_getaffinity(0)), cpuset=(cg/"cpuset.cpus.effective").read_text().strip(),
                siblings=Path("/sys/devices/system/cpu/cpu1/topology/thread_siblings_list").read_text().strip(),
                plan_sha256=digest(args.frozen), controller_sha256=digest(ROOT/"controller"), files=identities)
    assert host["affinity"] == [1] and host["cpuset"] == host["siblings"] == "1"
    artifacts = {}
    for solver, expected in plan["binaries"].items():
        path = ROOT / "bin" / solver
        assert digest(path) == expected
        artifacts[solver] = dict(name="Main", mode="exec", data_b64=base64.b64encode(path.read_bytes()).decode())
    out = ROOT / "output"
    out.mkdir()
    with ExitStack() as stack:
        urls = {}
        for i, arm in enumerate(plan["protocol"]["arms"]):
            enabled = arm == "observe"
            env = environment(plan, arm)
            opts = dict(runtime_image=image, latency_bound=enabled)
            ports = 18511 + 2*i
            roles = {}
            for role in ("worker", "controller"):
                path = args.work_root / (arm+"-"+role)
                path.mkdir(mode=0o755)
                roles[role] = dict(env, AONOHAKO_WORK_ROOT=str(path))
            worker = argparse.Namespace(server=str(runtime/"server"), **opts)
            controller = argparse.Namespace(server=str(ROOT/"controller"), **opts)
            backend = stack.enter_context(api.server(worker, ports, enabled, operator_env=roles["worker"], umask=0o022))
            urls[arm] = stack.enter_context(api.server(controller, ports+1, enabled, remote=backend, operator_env=roles["controller"], umask=0o022))
        journal = stack.enter_context((out/"trials.jsonl").open("x"))
        traces = stack.enter_context((out/"exec-trace.txt").open("x"))
        trace = args.trace_dir/"trace"
        for i, (rep, cell, arm) in enumerate(schedule(plan, args.phase)):
            body = request(plan, cell, artifacts[cell[1]])
            trace.write_text("\n")
            start = time.monotonic_ns()
            result, stdout = api.post(urls[arm], "/execute", body, timeout=205)
            elapsed = time.monotonic_ns() - start
            events = [l for l in trace.read_text().splitlines() if "sched_process_exec:" in l]
            traces.write(json.dumps([i,events])+"\n")
            journal.write(json.dumps(dict(index=i, rep=rep, cell=cell, arm=arm, endpoint=arm,
                                          request_sha256=hashlib.sha256(json.dumps(body).encode()).hexdigest(),
                                          result=result, stdout=stdout, elapsed_ns=elapsed),separators=(",",":"))+"\n")
            journal.flush()
    (out/"platform.json").write_text(json.dumps(host)+"\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("phase", choices=("primary", "repeat"))
    for name in ("work-root", "trace-dir", "frozen"):
        parser.add_argument("--"+name,type=Path,required=True)
    main(parser.parse_args())
