"""Compare two online policies and separately execute every required native fallback."""
from contextlib import ExitStack
import argparse
import base64
import json
import os
import time
from pathlib import Path

import verify_durante_observation as api
from coin_panel import environment, request, sha
from cutoff import decision, orders, price_for

ROOT = Path(__file__).resolve().parent


def main(args):
    plan = json.loads(args.frozen.read_bytes())
    rt = plan["runtime"]
    for filename, digest in rt["files"].items():
        api.require(sha((Path("/opt/durante")/filename).read_bytes()) == digest, "different sealed executable")
    api.require(sha((ROOT/"controller").read_bytes()) == plan["controller"] and
                sha((ROOT/"runtime.squashfs").read_bytes()) == rt["image"].split(":")[1], "different controller/image")
    operator = json.loads((ROOT/"operator.json").read_bytes())
    artifacts = {}
    for name, digest in plan["binaries"].items():
        blob = (ROOT/"bin"/name).read_bytes()
        api.require(sha(blob) == digest, "different solver")
        artifacts[name] = blob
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
    with ExitStack() as stack:
        endpoints = {}
        for i, price in enumerate(("lower", "upper")):
            config = plan if price == "lower" else dict(plan, policy=plan["upper_policy"], binding=plan["upper_binding"])
            port = 18511 + 2*i
            settings = {}
            for role in ("worker", "public"):
                work = args.work_root / (price + "-" + role)
                work.mkdir(mode=0o755)
                settings[role] = {**environment(operator, config, role == "public"), "AONOHAKO_WORK_ROOT":str(work)}
            worker = stack.enter_context(api.server(embedded, port, False, operator_env=settings["worker"], umask=0o022))
            endpoints[price] = stack.enter_context(api.server(public, port+1, False, remote=worker, operator_env=settings["public"], umask=0o022))
        traces = stack.enter_context((out/"exec-trace.txt").open("x"))
        rows = stack.enter_context((out/"trials.jsonl").open("x"))
        for index, (cell, order) in enumerate(orders(plan, args.phase)):
            _, size, solver, limit = cell
            group = dict(index=index, cell=cell, requests={}, routes={}, timings={})
            for arm in order:
                trace = args.trace_dir / "trace"
                trace.write_text("\n")
                pending = []
                start = time.monotonic_ns()
                artifact = dict(name="Main", mode="exec", data_b64=base64.b64encode(artifacts[solver]).decode())
                encoded = time.monotonic_ns()
                label = arm
                while True:
                    measured = label in ("baseline", "adaptive")
                    price = price_for(plan, label, size, limit) if measured else "lower"
                    body = request(plan, cell, artifact, "clock" if measured else "native")
                    begin = time.monotonic_ns()
                    receipt, stdout = api.post(endpoints[price], "/execute", body, timeout=205)
                    returned = time.monotonic_ns()
                    pending.append((label, body, receipt, stdout, begin, returned))
                    if measured:
                        choice = decision(receipt, price, plan["upper"], limit)
                        group["routes"][label] = choice
                        if choice == "fallback":
                            label += "_fallback"
                            continue
                    break
                end = time.monotonic_ns()
                group["timings"][arm] = dict(start=start, encoded=encoded, end=end)
                # Read and attribute the kernel trace and hash wire bodies after the timed arm.
                events = [s for s in trace.read_text().splitlines() if "sched_process_exec:" in s]
                boundaries = [i for i, s in enumerate(events) if "filename=/opt/durante/server " in s]
                api.require(len(boundaries) == len(pending), "unexpected number of traced judge workers")
                boundaries[0] = 0
                for call, left, right in zip(pending, boundaries, boundaries[1:] + [len(events)]):
                    label, body, receipt, stdout, begin, returned = call
                    traces.write(json.dumps([index, label, events[left:right]]) + "\n")
                    group["requests"][label] = dict(request_sha256=sha(json.dumps(body).encode()),
                        receipt=receipt, stdout=stdout, begin=begin, returned=returned)
            rows.write(json.dumps(group, separators=(",", ":")) + "\n")
            rows.flush()
    host["after"] = cpu()
    (out/"platform.json").write_text(json.dumps(host)+"\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("phase",choices=("primary","repeat"))
    for arg in ("work-root","trace-dir","frozen"):
        parser.add_argument("--"+arg,type=Path,required=True)
    main(parser.parse_args())
