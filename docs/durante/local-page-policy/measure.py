"""Compare native executions with the host's page policy and with per-process THP disabled."""
import argparse
import ctypes
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path, PurePosixPath
import platform
import shutil
import signal
from statistics import median
import subprocess
import tarfile
import tempfile
import time

HERE = Path(__file__).resolve().parent
REG = HERE.parent / "cloud-run-long-clock/registration.json"
REG_SHA = "2a10b48815d410a198d0932bb95fc84b8fbbe17eb13bda8d6ad33a5c2a9b352a"
PR_SET_THP_DISABLE, PR_GET_THP_DISABLE = 41, 42


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def unpack(archive, destination, expected):
    if digest(archive) != expected:
        raise ValueError(f"different sealed archive {archive}")
    with tarfile.open(archive) as source:
        for item in source:
            path = PurePosixPath(item.name)
            if not item.isfile() or path.is_absolute() or ".." in path.parts:
                raise ValueError("unexpected archive member")
            out = destination / path
            out.parent.mkdir(exist_ok=True, parents=True)
            with out.open("xb") as stream:
                shutil.copyfileobj(source.extractfile(item), stream)
            out.chmod(0o755 if item.mode & 0o111 else 0o644)


def prctl(option, value=0):
    call = ctypes.CDLL(None, use_errno=True).prctl
    call.argtypes = [ctypes.c_int] + [ctypes.c_ulong] * 4
    call.restype = ctypes.c_int
    ret = call(option, value, 0, 0, 0)
    if ret < 0:
        raise OSError(ctypes.get_errno(), os.strerror(ctypes.get_errno()))
    return ret


def schedule(cases):
    for rep in range(7):
        keys = sorted(cases, key=lambda name: sha256(f"{rep}/{name}".encode()).digest())
        for pos, key in enumerate(keys):
            for bit in ((0, 1) if (pos + rep) % 2 == 0 else (1, 0)):
                yield rep, key, bit


def run_case(case, argv, root, bit):
    prctl(PR_SET_THP_DISABLE, bit)
    if prctl(PR_GET_THP_DISABLE) != bit:
        raise ValueError("page policy did not take effect")
    with (root / case["input"]).open("rb") as data, tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        start = time.monotonic_ns()
        child = subprocess.Popen(argv, stdin=data, stdout=out, stderr=err, cwd=root, start_new_session=True)
        try:
            signal.alarm(60)
            _, status, usage = os.wait4(child.pid, 0)
        except BaseException:
            os.killpg(child.pid, signal.SIGKILL)
            child.wait()
            raise
        finally:
            signal.alarm(0)
        elapsed = time.monotonic_ns() - start
        child.returncode = os.waitstatus_to_exitcode(status)
        out.seek(0)
        actual = file_digest(out, "sha256").hexdigest()
        if child.returncode or err.tell() or actual != case["stdout_sha256"]:
            raise ValueError(f"wrong output, termination or stderr for {case['case']}")
    user = round(usage.ru_utime * 1_000_000) * 1000
    system = round(usage.ru_stime * 1_000_000) * 1000
    return dict(case=case["case"], thp_disabled=bit, cpu_ns=user + system, user_ns=user, system_ns=system,
                minor_faults=usage.ru_minflt, major_faults=usage.ru_majflt, peak_rss_kib=usage.ru_maxrss,
                elapsed_ns=elapsed, stdout_sha256=actual, program_sha256=case["program_sha256"],
                input_sha256=case["input_sha256"])


def measure(panel, runtime, cpu):
    if digest(REG) != REG_SHA or prctl(PR_GET_THP_DISABLE) != 0:
        raise ValueError("unexpected registration or initial process page policy")
    reg = json.loads(REG.read_bytes())
    cases = {c["case"]: c for c in reg["targets"] if c["runtime"] in ("beam", "js")}
    if len(cases) != 4:
        raise ValueError("expected both problem inputs for both runtimes")
    os.sched_setaffinity(0, {cpu})
    if os.sched_getaffinity(0) != {cpu}:
        raise ValueError("launcher affinity did not take effect")
    def timeout(signum, frame):
        raise TimeoutError("native process exceeded 60 seconds")
    signal.signal(signal.SIGALRM, timeout)
    with tempfile.TemporaryDirectory() as temp:
        temp = Path(temp)
        unpack(panel, temp / "panel", reg["payload_sha256"])
        unpack(runtime, temp / "runtime", reg["runtime_bundle_sha256"])
        root = temp / "panel/targets"
        erlang = temp / "runtime/erlang"
        bindir, = erlang.glob("erts-*/bin")
        node = temp / "runtime/node/bin/node"
        os.environ.update(ROOTDIR=str(erlang), BINDIR=str(bindir), EMU="beam", PROGNAME="erl")
        executables = {"beam": digest(bindir / "beam.smp"), "js": digest(node)}
        for case in cases.values():
            if (executables[case["runtime"]] != reg["runtime_sha256"][case["runtime"]]
                    or digest(root / case["program"]) != case["program_sha256"]
                    or digest(root / case["input"]) != case["input_sha256"]
                    or digest(root / case["expected"]) != case["stdout_sha256"]):
                raise ValueError("different runtime, input, program or answer")
        commands = {"beam": [str(bindir / "erlexec"), "+S", "1:1", "+SDcpu", "1", "+SDio", "1", "-noshell",
                             "-pa", str(root / "bin"), "-s", "managed_panel", "main", "-s", "erlang", "halt"],
                    "js": [str(node), str(root / "src/solve.js")]}
        runs = []
        try:
            for rep, key, bit in schedule(cases):
                runs.append(dict(rep=rep, **run_case(cases[key], commands[cases[key]["runtime"]], root, bit)))
        finally:
            prctl(PR_SET_THP_DISABLE, 0)
    metrics = ("cpu_ns", "user_ns", "system_ns", "minor_faults", "major_faults", "peak_rss_kib")
    totals = {}
    for key in cases:
        totals[key] = {}
        for bit in (0, 1):
            group = [r for r in runs if r["case"] == key and r["thp_disabled"] == bit]
            totals[key][str(bit)] = {m: median(r[m] for r in group) for m in metrics}
    thp = Path("/sys/kernel/mm/transparent_hugepage")
    model = next(line.partition(":")[2].strip() for line in Path("/proc/cpuinfo").read_text().splitlines()
                 if line.startswith("model name"))
    return dict(kernel=platform.release(), cpu_model=model, affinity=[cpu], global_thp=(thp / "enabled").read_text().strip(),
                defrag=(thp / "defrag").read_text().strip(), registration_sha256=REG_SHA,
                runtime_sha256=executables, runs=runs, medians=totals)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--panel", type=Path, required=True)
    cli.add_argument("--runtime", type=Path, required=True)
    cli.add_argument("--cpu", type=int, required=True)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    result = measure(args.panel, args.runtime, args.cpu)
    with args.output.open("x") as output:
        json.dump(result, output, indent=2, sort_keys=True)
        output.write("\n")
    print(f"Verified {len(result['runs'])} launches on CPU {args.cpu}.")
