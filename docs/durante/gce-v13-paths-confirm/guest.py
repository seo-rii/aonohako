"""Run three isolated public controllers over sealed workers, with one ordinary call per arm."""
import argparse
import base64
from contextlib import ExitStack
import json
import os
from pathlib import Path
import time

import verify_durante_observation as api
from confirm_panel import environment_for, ordinary, schedule
from panel import sha

ROOT = Path(__file__).resolve().parent


def main(args):
    plan = json.loads(args.frozen.read_bytes())
    runtime = plan["runtime"]
    for name,digest in runtime["files"].items():
        api.require(sha((Path("/opt/durante")/name).read_bytes()) == digest, "different sealed worker")
    api.require(sha((ROOT/"controller").read_bytes()) == plan["protocol"]["controller_sha256"] and
                sha((ROOT/"runtime.squashfs").read_bytes()) == runtime["image"].split(":")[1],"wrong image or controller")
    cpu = lambda: next(l for l in Path("/proc/stat").read_text().splitlines() if l.startswith("cpu1 "))
    cg = Path("/sys/fs/cgroup")/Path("/proc/self/cgroup").read_text().strip().split("::")[-1].lstrip("/")
    host = dict(phase=args.phase, boot_sha256=sha(Path("/proc/sys/kernel/random/boot_id").read_text().strip().encode()),
                affinity=sorted(os.sched_getaffinity(0)),cpuset=(cg/"cpuset.cpus.effective").read_text().strip(),
                siblings=Path("/sys/devices/system/cpu/cpu1/topology/thread_siblings_list").read_text().strip(),
                plan_sha256=sha(args.frozen.read_bytes()),controller_sha256=sha((ROOT/"controller").read_bytes()),before=cpu())
    api.require(host["affinity"] == [1] and host["cpuset"] == host["siblings"] == "1","CPU placement")
    artifacts = {}
    for solver,digest in plan["binaries"].items():
        binary = (ROOT/"bin"/solver).read_bytes()
        api.require(sha(binary) == digest, "different contestant")
        artifacts[solver] = dict(name="Main",mode="exec",data_b64=base64.b64encode(binary).decode())
    operator = json.loads((ROOT/"operator.json").read_bytes())
    options = dict(runtime_image=runtime["image"],latency_bound=False)
    worker = argparse.Namespace(server="/opt/durante/server",**options)
    controller = argparse.Namespace(server=str(ROOT/"controller"),**options)
    out = ROOT/"output"
    out.mkdir()
    with ExitStack() as stack:
        endpoints = {}
        for i,arm in enumerate(plan["protocol"]["arms"]):
            envs = {}
            for role in ("worker","controller"):
                path = args.work_root/(arm+"-"+role)
                path.mkdir(mode=0o755)
                envs[role] = dict(environment_for(operator,plan,arm,role=="controller"), AONOHAKO_WORK_ROOT=str(path))
            port = 18511+2*i
            backend = stack.enter_context(api.server(worker,port,False,operator_env=envs["worker"],umask=0o022))
            endpoints[arm] = stack.enter_context(api.server(controller,port+1,False,remote=backend,operator_env=envs["controller"],umask=0o022))
        trace = args.trace_dir/"trace"
        journal = stack.enter_context((out/"trials.jsonl").open("x"))
        traces = stack.enter_context((out/"exec-trace.txt").open("x"))
        for index,(rep,cell,arm) in enumerate(schedule(plan,args.phase)):
            body = ordinary(plan,cell,artifacts[cell[1]])
            trace.write_text("\n")
            start = time.monotonic_ns()
            result,stdout = api.post(endpoints[arm],"/execute",body,timeout=205)
            elapsed = time.monotonic_ns()-start
            lines = [s for s in trace.read_text().splitlines() if "sched_process_exec:" in s]
            traces.write(json.dumps([index,lines])+"\n")
            journal.write(json.dumps(dict(index=index,rep=rep,cell=cell,arm=arm,request_sha256=sha(json.dumps(body).encode()),
                                          elapsed_ns=elapsed,result=result,stdout=stdout),separators=(",",":"))+"\n")
            journal.flush()
    host["after"]=cpu()
    (out/"platform.json").write_text(json.dumps(host)+"\n")


if __name__ == "__main__":
    p=argparse.ArgumentParser()
    p.add_argument("phase",choices=("primary","repeat"))
    for opt in ("work-root","trace-dir","frozen"):
        p.add_argument("--"+opt,type=Path,required=True)
    main(p.parse_args())
