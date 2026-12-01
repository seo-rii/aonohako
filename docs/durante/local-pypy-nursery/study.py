"""Compare the same registered PyPy programs at fixed nursery sizes on one CPU."""
import argparse
import ctypes
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from statistics import median
import subprocess
import tempfile
import time

HERE = Path(__file__).resolve().parent
PYPY = "755160a356d823c0a133b54742890ddc0315ffffd4615166ccfaf4e70f7259d9"
LIBPYPY = "47c53a0aba3b9ab3d3e8fcfbbff387bdab62313df00191129c6a9e114f980e35"
PROGRAM = "40865a0da310bea560b5a4d44eb85305f3bd82859944aef5ccc5c6d73080b6ca"
CASES = {
    "subset-sum": ("604c3a5d3db4618e80b1e782ea6df761bb60d6af6ca65a70e48cd0b7364fe115",
                   "c9781e024e454d20da3229dc16cc680263fcb67c0291135fe56fe42e71d8b5d8"),
    "euler-trail": ("5c808f12c09e0b5ad7213eaf84d664d24f1415101a59091b7419b517fd9adf07",
                    "17bb5724af97391dc7c4bf511438e7e16e54742835d20b6a4708cbe84a739fb7"),
}
MODES = ("auto", "4M", "16M", "64M", "128M", "256M")
REPEATS = 5
METRICS = ("cpu_ns", "user_ns", "system_ns", "elapsed_ns", "minor_faults", "major_faults", "peak_rss_kib")
PROBE = """
import ctypes, gc, json, sys
s = gc.get_stats()
mask = int(next(line.split()[1] for line in open('/proc/self/status') if line.startswith('Cpus_allowed:')).replace(',', ''), 16)
libs = sorted({line.split()[-1] for line in open('/proc/self/maps') if '/' in line})
print(json.dumps(dict(nursery_bytes=s._s.nursery_size, nursery_display=s.nursery_size,
    affinity=[i for i in range(mask.bit_length()) if mask & (1 << i)], thp_disable=ctypes.CDLL(None).prctl(42,0,0,0,0),
    version=sys.version, libraries=[p for p in libs if any(p.endswith(n) for n in
    ('/libpypy3.11-c.so','/libc.so.6','/ld-linux-x86-64.so.2'))])))
"""


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def schedule():
    for rep in range(REPEATS):
        choices = [(case, mode) for case in CASES for mode in MODES]
        order = sorted(choices, key=lambda pair: sha256(f"pypy-nursery/{rep}/{pair[0]}/{pair[1]}".encode()).digest())
        for case, mode in order:
            yield rep, case, mode


def prctl(option, value=0, flags=0):
    call = ctypes.CDLL(None, use_errno=True).prctl
    call.argtypes = [ctypes.c_int] + [ctypes.c_ulong] * 4
    call.restype = ctypes.c_int
    result = call(option, value, flags, 0, 0)
    if result < 0:
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error))
    return result


def trace(path):
    log = path.read_text()
    sizes = [int(x) for x in re.findall(r"^nursery size: (\d+)$", log, re.M)]
    require(sizes, "missing nursery event from measured PyPy")
    cache = re.findall(r"^L2cache = (\d+)$", log, re.M)
    return dict(nursery_events=sizes, detected_cache_bytes=int(cache[-1]) if cache else None)


def collect(args):
    runtime = args.pypy.resolve()
    require(digest(runtime) == PYPY and args.cpu in os.sched_getaffinity(0), "runtime or CPU differs")
    require(bool(args.loader) == bool(args.library_path), "loader and library path must be supplied together")
    command = [str(runtime)]
    if args.loader:
        command = [str(args.loader.resolve()), "--library-path", str(args.library_path.resolve()), *command]
    program = (args.panel / "src/solve.py").resolve()
    require(digest(program) == PROGRAM, "unregistered program")
    for key, (stdin, stdout) in CASES.items():
        require(digest(args.panel / "inputs" / (key + ".in")) == stdin and
                digest(args.panel / "inputs" / (key + ".out")) == stdout, "unregistered input or expected answer")
    previous = prctl(42)
    require(previous in (0, 1, 3), "unknown process THP policy")
    os.sched_setaffinity(0, {args.cpu})
    prctl(41, 1)
    try:
        require(prctl(42) == 1, "cannot disable process THP")
        with tempfile.TemporaryDirectory() as tmp:
            return run(command, args, program, Path(tmp))
    finally:
        prctl(41, int(previous != 0), previous & 2)


def run(command, args, program, tmp):
    probes, rows = {}, []
    log = tmp / "nursery.log"
    base = dict(PATH=os.defpath, LC_ALL="C", PYTHONNOUSERSITE="1", PYTHONDONTWRITEBYTECODE="1",
                PYPYLOG="gc-set-nursery-size,gc-hardware:" + str(log))
    if args.python_home:
        base["PYTHONHOME"] = str(args.python_home.resolve())
    envs = {m: (base if m == "auto" else dict(base, PYPY_GC_NURSERY=m)) for m in MODES}
    for mode in MODES:
        log.unlink(missing_ok=True)
        proc = subprocess.run([*command, "-c", PROBE], env=envs[mode], check=True, capture_output=True)
        require(not proc.stderr, "PyPy probe wrote stderr")
        p = json.loads(proc.stdout)
        paths = [Path(s) for s in p.pop("libraries")]
        p["library_sha256"] = {lib.name: digest(lib) for lib in paths}
        probes[mode] = dict(**p, **trace(log))
    for ordinal, (rep, case, mode) in enumerate(schedule(), 1):
        log.unlink(missing_ok=True)
        with (args.panel / "inputs" / (case + ".in")).open("rb") as source, tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
            start = time.monotonic_ns()
            with subprocess.Popen([*command, str(program)], stdin=source, stdout=out, stderr=err, env=envs[mode]) as child:
                _, status, usage = os.wait4(child.pid, 0)
                child.returncode = os.waitstatus_to_exitcode(status)
            elapsed = time.monotonic_ns() - start
            out.seek(0)
            actual = sha256(out.read()).hexdigest()
            require(child.returncode == 0 and err.tell() == 0 and actual == CASES[case][1], "failed program or incorrect output")
        user = round(usage.ru_utime * 1000000) * 1000
        system = round(usage.ru_stime * 1000000) * 1000
        rows.append(dict(ordinal=ordinal, rep=rep, case=case, mode=mode, user_ns=user, system_ns=system, cpu_ns=user + system,
                         elapsed_ns=elapsed, minor_faults=usage.ru_minflt, major_faults=usage.ru_majflt,
                         peak_rss_kib=usage.ru_maxrss, returncode=child.returncode, stdout_sha256=actual, **trace(log)))
    model = next(l.split(":", 1)[1].strip() for l in Path("/proc/cpuinfo").read_text().splitlines() if l.startswith("model name"))
    return dict(cpu=args.cpu, cpu_model=model, kernel=os.uname().release, thp_disable=prctl(42), probes=probes, rows=rows,
                executable_sha256=PYPY, program_sha256=PROGRAM, input_sha256={k:v[0] for k,v in CASES.items()})


def summarize(data):
    require(data["thp_disable"] == 1 and data["executable_sha256"] == PYPY and data["program_sha256"] == PROGRAM
            and data["input_sha256"] == {k:v[0] for k,v in CASES.items()}, "different runtime, page policy or artifacts")
    probes = data["probes"]
    require(set(probes) == set(MODES), "incomplete probes")
    for m, probe in probes.items():
        n = probe["nursery_bytes"]
        require(probe["affinity"] == [data["cpu"]] and probe["thp_disable"] == 1 and n == probe["nursery_events"][-1]
                and (m == "auto" or n == int(m[:-1]) * 2**20), "incorrect measured nursery or process policy")
        require(probe["library_sha256"].get("libpypy3.11-c.so") == LIBPYPY and
                set(probe["library_sha256"]) == {"libpypy3.11-c.so", "libc.so.6", "ld-linux-x86-64.so.2"}
                and probe["library_sha256"] == probes["auto"]["library_sha256"] and
                probe["version"] == probes["auto"]["version"], "inconsistent runtime libraries")
    groups = {(k,m): [] for k in CASES for m in MODES}
    for i, (r, (rep, case, mode)) in enumerate(zip(data["rows"], schedule(), strict=True), 1):
        require((r["ordinal"], r["rep"], r["case"], r["mode"]) == (i,rep,case,mode), "wrong trial order")
        require(r["returncode"] == 0 and r["stdout_sha256"] == CASES[case][1] and
                r["nursery_events"] == probes[mode]["nursery_events"] and
                r["detected_cache_bytes"] == probes[mode]["detected_cache_bytes"], "wrong result or measured nursery")
        require(all(type(r[k]) is int and r[k] >= 0 for k in METRICS) and
                r["cpu_ns"] == r["user_ns"] + r["system_ns"] > 0 and r["elapsed_ns"] > 0, "invalid measurement")
        groups[case,mode].append(r)
    return {k: {mode: {f:median(r[f] for r in groups[k,mode]) for f in METRICS} for mode in MODES} for k in CASES}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    cmds = parser.add_subparsers(dest="cmd", required=True)
    collect_cli = cmds.add_parser("collect")
    for option in ("panel", "pypy", "out"):
        collect_cli.add_argument("--" + option, required=True, type=Path)
    collect_cli.add_argument("--cpu", required=True, type=int)
    for option in ("loader", "library-path", "python-home"):
        collect_cli.add_argument("--" + option, type=Path)
    replay = cmds.add_parser("replay")
    replay.add_argument("evidence", type=Path, nargs="?", default=HERE / "evidence.json")
    args = parser.parse_args()
    if args.cmd == "collect":
        if args.out.exists():
            parser.error("output must be a new file")
        result = collect(args)
        result["medians"] = summarize(result)
        with args.out.open("x") as out:
            json.dump(result, out, indent=2, sort_keys=True)
            out.write("\n")
    else:
        result = json.loads(args.evidence.read_bytes())
        require(summarize(result) == result["medians"], "reported medians differ")
        print(json.dumps(result["medians"], sort_keys=True, indent=2))
