"""Run registered paired Go microbenchmarks on the single selected logical CPU."""
import hashlib
import json
import os
from pathlib import Path
import subprocess


def main():
    root = Path.cwd()
    plan = json.loads(Path("protocol.json").read_bytes())
    cpu = plan["cpu"]
    affinity = sorted(os.sched_getaffinity(0))
    siblings = Path(f"/sys/devices/system/cpu/cpu{cpu}/topology/thread_siblings_list").read_text().strip()
    if affinity != [cpu] or siblings != str(cpu):
        raise ValueError("wrong CPU placement")
    out = Path("output")
    out.mkdir()
    platform = {"affinity": affinity, "siblings": siblings, "uname": os.uname().release,
                "boot_sha256": hashlib.sha256(Path("/proc/sys/kernel/random/boot_id").read_bytes().strip()).hexdigest()}
    (out / "platform.json").write_text(json.dumps(platform, indent=2) + "\n")
    for name, fixture in plan["fixtures"].items():
        data = (root / "runtime" / name).read_bytes()
        if len(data) != fixture["bytes"] or hashlib.sha256(data).hexdigest() != fixture["sha256"]:
            raise ValueError("fixture differs: " + name)
    env = {**os.environ, "GOMAXPROCS": "1", "GOGC": str(plan["gogc"]), "GOMEMLIMIT": "off",
           "AONOHAKO_BENCH_V13_ROOT": str(root / "runtime")}
    with (out / "trials.jsonl").open("w") as stream:
        for pair in range(plan["rounds"]):
            order = ("base", "candidate") if pair % 2 == 0 else ("candidate", "base")
            for arm in order:
                run = subprocess.run([str(root / "bench" / arm), "-test.run=^$", "-test.cpu=1",
                                      "-test.bench=^BenchmarkInstallationV13$", "-test.benchmem",
                                      f"-test.benchtime={plan['iterations']}x"], env=env, check=True,
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=120)
                stream.write(json.dumps({"round": pair, "arm": arm, "stdout": run.stdout}) + "\n")


if __name__ == "__main__":
    main()
