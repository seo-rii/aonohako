"""Validate one fresh, pinned VM invocation per registered input using Linux wait4."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import signal
from statistics import median
import subprocess
import tempfile
import time

from long_cases import HERE, export


def commands(root, cli):
    otp = [cli.erl, "+S", "1:1", "+SDcpu", "1", "+SDio", "1", "-noshell"]
    return {
        "jvm": ([cli.java, "-XX:ActiveProcessorCount=1", "-XX:+UseSerialGC", "-Xmx512m", "-cp", root / "bin", "Main"],
                [cli.java, "-version"]),
        "beam": ([*otp, "-pa", root / "bin", "-s", "managed_panel", "main", "-s", "erlang", "halt"],
                 [*otp, "-eval", 'io:format("~s~n",[erlang:system_info(system_version)]),halt().']),
        "pypy": ([cli.pypy, root / "src/solve.py"], [cli.pypy, "--version"]),
        "js": ([cli.node, root / "src/solve.js"], [cli.node, "--version"]),
    }


def order(names):
    return [(key, rep) for rep in range(3)
            for key in sorted(names, key=lambda n: sha256(f"long-managed/{rep}/{n}".encode()).digest())]


def timed_out(signum, frame):
    raise TimeoutError("native child exceeded 120 seconds")


def run(argv, root, record):
    data = root / record["input"]
    expected = (root / record["expected"]).read_bytes()
    with data.open("rb") as source, tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as error:
        start = time.monotonic_ns()
        child = subprocess.Popen(argv, stdin=source, stdout=output, stderr=error, cwd=root, start_new_session=True)
        signal.alarm(120)
        try:
            _, status, usage = os.wait4(child.pid, 0)
        except BaseException:
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            child.wait()
            raise
        finally:
            signal.alarm(0)
        child.returncode = os.waitstatus_to_exitcode(status)
        elapsed = time.monotonic_ns() - start
        output.seek(0)
        result = output.read()
        if child.returncode or result != expected:
            error.seek(0)
            raise RuntimeError(f"{record['case']} returned {child.returncode} or unexpected stdout: {error.read(160)!r}")
    user = round(usage.ru_utime * 1_000_000) * 1000
    system = round(usage.ru_stime * 1_000_000) * 1000
    return dict(runtime=record["runtime"], program_sha256=record["program_sha256"], input_sha256=record["input_sha256"],
                stdout_sha256=sha256(result).hexdigest(), returncode=child.returncode, cpu_ns=user + system,
                user_ns=user, system_ns=system, elapsed_ns=elapsed, max_rss_kib=usage.ru_maxrss)


def summarize(evidence, manifest):
    targets = {r["case"]: r for r in manifest["targets"]}
    if (evidence["registration_sha256"] != sha256((HERE / "registration.json").read_bytes()).hexdigest()
            or set(evidence["versions"]) != {r["runtime"] for r in targets.values()}
            or evidence["affinity"] != [evidence["cpu"]] or not evidence["cpu_model"]):
        raise ValueError("wrong source registration, runtime or CPU pin")
    groups = {k: [] for k in targets}
    for position, ((key, rep), row) in enumerate(zip(order(targets), evidence["trials"], strict=True), 1):
        t = targets[key]
        if ((row["case"], row["rep"], row["ordinal"]) != (key, rep, position) or row["returncode"] != 0
                or any(row[k] != t[k] for k in ("runtime", "input_sha256", "program_sha256", "stdout_sha256"))
                or any(type(row[k]) is not int or row[k] < 0 for k in ("user_ns", "system_ns", "cpu_ns"))
                or row["cpu_ns"] <= 0 or row["cpu_ns"] != row["user_ns"] + row["system_ns"]
                or row["elapsed_ns"] <= 0 or row["max_rss_kib"] <= 0):
            raise ValueError(f"changed CPU accounting, schedule or output at {key}/{rep}")
        groups[key].append(row["cpu_ns"])
    return {k: median(values) for k, values in groups.items()}


def collect(cli):
    available = sorted(os.sched_getaffinity(0))
    cpu = min(available) if cli.cpu is None else cli.cpu
    os.sched_setaffinity(0, {cpu})
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder) / "panel"
        manifest = export(root)
        launch = commands(root, cli)
        versions = {lang: subprocess.check_output(v, stderr=subprocess.STDOUT, text=True, timeout=30).strip()
                    for lang, (_, v) in launch.items()}
        if "pypy" not in versions["pypy"].lower():
            raise ValueError("--pypy must launch PyPy")
        model = next(line.partition(":")[2].strip() for line in Path("/proc/cpuinfo").read_text().splitlines()
                     if line.startswith("model name"))
        receipt = dict(cpu=cpu, affinity=sorted(os.sched_getaffinity(0)), cpu_model=model,
                       kernel=platform.release(), versions=versions,
                       registration_sha256=sha256((HERE / "registration.json").read_bytes()).hexdigest(), trials=[])
        targets = {r["case"]: r for r in manifest["targets"]}
        signal.signal(signal.SIGALRM, timed_out)
        for position, (key, rep) in enumerate(order(targets), 1):
            target = targets[key]
            row = run(launch[target["runtime"]][0], root, target)
            receipt["trials"].append(dict(case=key, rep=rep, ordinal=position, **row))
        summarize(receipt, manifest)
        with cli.out.open("x") as dest:
            json.dump(receipt, dest, sort_keys=True, indent=2)
            dest.write("\n")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for lang, default in (("java","java"), ("erl","erl"), ("pypy","pypy3"), ("node","node")):
        cli.add_argument("--" + lang, default=default)
    cli.add_argument("--cpu", type=int)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--out", type=Path, help="new file for a fresh collection")
    mode.add_argument("--replay", type=Path, default=HERE / "local.json", help="native receipt file to verify")
    args = cli.parse_args()
    if args.out:
        collect(args)
    else:
        manifest = json.loads((HERE / "registration.json").read_bytes())
        result = summarize(json.loads(args.replay.read_bytes()), manifest)
        for key, ns in result.items():
            print(f"{key}: {ns / 1e6:.3f} ms")
