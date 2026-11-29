"""Execute a real lower work clock, independent native control and conditional native fallback."""
import argparse
import base64
import json
import os
from pathlib import Path

import verify_durante_observation as api
from panel import environment, request, route, schedule, sha

ROOT = Path(__file__).resolve().parent


def main(args):
    plan = json.loads(args.frozen.read_bytes())
    rt = plan["runtime"]
    for filename, digest in rt["files"].items():
        api.require(sha((Path("/opt/durante")/filename).read_bytes()) == digest, "different sealed executable")
    api.require(sha((ROOT/"controller").read_bytes()) == plan["controller"] and
                sha((ROOT/"runtime.squashfs").read_bytes()) == rt["image"].split(":")[1], "different controller/image")
    operator = json.loads((ROOT/"operator.json").read_bytes())
    env = {}
    for role in ("worker","public"):
        work = args.work_root/role
        work.mkdir(mode=0o755)
        env[role] = environment(operator, plan, role == "public")
        env[role]["AONOHAKO_WORK_ROOT"] = str(work)
    artifacts = {}
    for name, digest in plan["binaries"].items():
        blob = (ROOT/"bin"/name).read_bytes()
        api.require(sha(blob) == digest, "different solver")
        artifacts[name] = dict(name="Main",mode="exec",data_b64=base64.b64encode(blob).decode())
    cgroup = Path("/sys/fs/cgroup")/Path("/proc/self/cgroup").read_text().strip().split("::")[-1].lstrip("/")
    boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    def cpu():
        return next(l for l in Path("/proc/stat").read_text().splitlines() if l.startswith("cpu1 "))
    host = dict(phase=args.phase, boot_sha256=sha(boot.encode()), cpus=sorted(os.sched_getaffinity(0)),
                cpuset=(cgroup/"cpuset.cpus.effective").read_text().strip(),
                siblings=Path("/sys/devices/system/cpu/cpu1/topology/thread_siblings_list").read_text().strip(),
                before=cpu(), plan_sha256=sha(args.frozen.read_bytes()))
    api.require(host["cpus"] == [1] and host["siblings"] == host["cpuset"] == "1", "CPU placement")
    out = ROOT/"output"
    out.mkdir()
    settings = dict(runtime_image=rt["image"],latency_bound=False)
    embedded = argparse.Namespace(server="/opt/durante/server",**settings)
    public = argparse.Namespace(server=str(ROOT/"controller"),**settings)
    with api.server(embedded,18511,False,operator_env=env["worker"],umask=0o022) as worker, \
         api.server(public,18512,False,remote=worker,operator_env=env["public"],umask=0o022) as endpoint, \
         (out/"trials.jsonl").open("x") as rows, (out/"exec-trace.txt").open("x") as traces:
        for index, (cell, order) in enumerate(schedule(plan,args.phase)):
            group = dict(index=index,cell=cell,requests={})
            for kind in order:
                body = request(plan,cell,artifacts[cell[2]],kind)
                trace = args.trace_dir/"trace"
                trace.write_text("\n")
                receipt, stdout = api.post(endpoint,"/execute",body,timeout=205)
                events = [s for s in trace.read_text().splitlines() if "sched_process_exec:" in s]
                traces.write(json.dumps([index,kind,events])+"\n")
                group["requests"][kind] = dict(request_sha256=sha(json.dumps(body).encode()),receipt=receipt,stdout=stdout)
                if kind == "clock":
                    if receipt["status"] not in ("Accepted","Time Limit Exceeded"):
                        raise ValueError("clock request: "+str(receipt.get("reason",receipt["status"])))
                    group["route"] = route(receipt,plan["upper"],cell[3])
                    if group["route"] == "fallback":
                        order.append("fallback")
            rows.write(json.dumps(group,separators=(",",":"))+"\n")
            rows.flush()
    host["after"] = cpu()
    (out/"platform.json").write_text(json.dumps(host)+"\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("phase",choices=("primary","repeat"))
    for arg in ("work-root","trace-dir","frozen"):
        parser.add_argument("--"+arg,type=Path,required=True)
    main(parser.parse_args())
