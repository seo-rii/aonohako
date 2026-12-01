"""Measure native user plus system CPU for the two exact emulator flavors on one CPU."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import resource
import socket
from statistics import median
import subprocess
import tempfile

from observe import HERE, MANAGED, SCHEDULERS, digest, read_panel


def measure(otp, payload):
    if socket.gethostname() != "beam-study.invalid":
        raise ValueError("requires the same isolated qualified hostname as the compatibility run")
    published = json.loads((HERE / "qualified-a/results.json").read_bytes())
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
    bindir, = otp.glob("erts-*/bin")
    for flavor, name in (("jit", "beam.smp"), ("emu", "beam.emu")):
        if digest(bindir / name) != published["flavors"][flavor]["executable_sha256"]:
            raise ValueError("different emulator executable")
    previous = json.loads((MANAGED / "durante-observations.json").read_bytes())
    if digest(bindir / "erlexec") != previous["vm_versions"]["beam"]["launcher_sha256"]:
        raise ValueError("different launcher")
    env = os.environ | dict(ROOTDIR=str(otp), BINDIR=str(bindir), EMU="beam", PROGNAME="erl", ERL_CRASH_DUMP="/dev/null")
    rows = []
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary) / "panel"
        panel, reg = read_panel(payload, root)
        cases = [r for r in panel["cases"] if r["language"] == "beam"]
        for rep in range(7):
            def order(case):
                return sha256(f"{rep}/{case['case']}".encode()).digest()
            for case in sorted(cases, key=order):
                flavors = ("jit", "emu") if order(case)[0] % 2 else ("emu", "jit")
                for flavor in flavors:
                    options = [] if flavor == "jit" else ["-emu_flavor", "emu"]
                    command = [bindir / "erlexec", *options, *SCHEDULERS, "-pa", str(root / "bin"),
                               "-s", "vm_suite", "main", "-s", "erlang", "halt"]
                    with (root / case["input"]).open("rb") as inp, tempfile.TemporaryFile() as out:
                        child = subprocess.Popen(command, stdin=inp, stdout=out, env=env, cwd=temporary)
                        _, status, usage = os.wait4(child.pid, 0)
                        child.returncode = os.waitstatus_to_exitcode(status)
                        out.seek(0)
                        observed = sha256(out.read()).hexdigest()
                        if child.returncode != 0 or observed != case["stdout_sha256"]:
                            raise ValueError("wrong native output at " + case["case"])
                    rows.append(dict(case=case["case"], rep=rep, flavor=flavor, stdout_sha256=observed,
                                     user_us=round(usage.ru_utime * 1_000_000), system_us=round(usage.ru_stime * 1_000_000)))
    ratios = {}
    for case in cases:
        groups = {}
        for flavor in ("jit", "emu"):
            times = [r["user_us"] + r["system_us"] for r in rows
                     if r["case"] == case["case"] and r["flavor"] == flavor]
            groups[flavor] = median(times)
        ratios[case["case"]] = dict(median_us=groups, emu_over_jit=groups["emu"] / groups["jit"])
    return dict(panel_sha256=reg["panel_sha256"], affinity=sorted(os.sched_getaffinity(0)), hostname=socket.gethostname(),
                cpu_model=next(line.split(":", 1)[1].strip() for line in Path("/proc/cpuinfo").read_text().splitlines()
                               if line.startswith("model name")), flavors=published["flavors"], cases=ratios, rows=rows)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--erlang", type=Path, required=True)
    cli.add_argument("--payload", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    args.output.write_text(json.dumps(measure(args.erlang.resolve(), args.payload), sort_keys=True, indent=2) + "\n")
