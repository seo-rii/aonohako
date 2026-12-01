"""Check ordinary managed submissions under the actual Durante v13 diagnostic client."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import resource
import shutil
import signal
import subprocess
import tarfile
from time import monotonic

HERE = Path(__file__).resolve().parent
FLAGS = ["-quiet", "-follow_children", "-disable_traces", "-vm_size", "32M", "-vmheap_size", "32M"]


def digest(path):
    with path.open("rb") as src:
        h = sha256()
        for chunk in iter(lambda: src.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def read_panel(payload, output):
    registration = json.loads((HERE / "registration.json").read_bytes())
    if digest(payload) != registration["payload_sha256"]:
        raise ValueError("payload does not match the enrolled archive")
    output.mkdir()
    with tarfile.open(payload) as tar:
        for member in tar:
            path = Path(member.name)
            if path.is_absolute() or ".." in path.parts or not member.isfile():
                raise ValueError("invalid sealed panel member")
            dest = output / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            with dest.open("xb") as out:
                shutil.copyfileobj(tar.extractfile(member), out)
    if digest(output / "panel.json") != registration["panel_sha256"]:
        raise ValueError("panel hash differs")
    panel = json.loads((output / "panel.json").read_bytes())
    if any(digest(output / name) != expected for name, expected in panel["files"].items()):
        raise ValueError("enrolled program or input changed")
    return panel, registration


def runtimes(args, root):
    erts, = args.erlang.glob("erts-*/bin")
    erl = str(erts / "erlexec")
    flags = ["+S", "1:1", "+SDcpu", "1", "+SDio", "1", "-noshell"]
    erl_env = dict(ROOTDIR=str(args.erlang), BINDIR=str(erts), EMU="beam", PROGNAME="erl")
    pypy_env = {"LD_LIBRARY_PATH": str(args.pypy_lib)} if args.pypy_lib else {}
    java, pypy, node = (str(p.resolve()) for p in (args.java, args.pypy, args.node))
    commands = {
        "jvm": ([java, "-XX:ActiveProcessorCount=1", "-XX:+UseSerialGC", "-Xmx512m", "-cp", str(root / "bin"), "Main"],
                [java, "-version"], {}, Path(java)),
        "beam": ([erl, *flags, "-pa", str(root / "bin"), "-s", "vm_suite", "main", "-s", "erlang", "halt"],
                 [erl, *flags, "-eval", 'io:format("~s~n",[erlang:system_info(system_version)]),halt().'],
                 erl_env, erts / "beam.smp"),
        "pypy": ([pypy, str(root / "src/solve.py")], [pypy, "--version"], pypy_env, Path(pypy)),
        "js": ([node, str(root / "src/solve.js")], [node, "--version"], {}, Path(node)),
    }
    details = {key: dict(executable_sha256=digest(exe), launcher_sha256=digest(Path(cmd[0])),
                         version=subprocess.check_output(version, env=os.environ | env, stderr=subprocess.STDOUT,
                                                         timeout=30, text=True).strip())
               for key, (cmd, version, env, exe) in commands.items()}
    return commands, details


def check_journals(directory):
    events = defaultdict(list)
    files = sorted(directory.glob("process-*.jsonl"))
    malformed = 0
    for path in files:
        for line in path.read_bytes().splitlines():
            try:
                event = json.loads(line)
                events[event["segment"]].append(event)
            except (ValueError, KeyError, TypeError):
                malformed += 1
    terminals = []
    for group in events.values():
        first, last = group[0], group[-1]
        if (first.get("event") in ("start", "segment_start") and first.get("authority") == "diagnostic_only"
                and first.get("rep_bytes_enabled") is True and first.get("cpuid_profile") == "x86-64-v2"
                and last.get("event") == "end" and last.get("valid") is True
                and last.get("threads_complete") is True and last.get("accounting_error") is False
                and type(last.get("instructions")) is int and last["instructions"] > 0):
            terminals.append(last)
    return dict(files=len(files), segments=len(events), valid_end_segments=len(terminals), malformed_lines=malformed,
                all_segments_have_valid_end=bool(events) and len(terminals) == len(events) and not malformed,
                instructions_from_valid_ends=sum(r["instructions"] for r in terminals),
                event_counts=dict(sorted(Counter(e.get("event") for g in events.values() for e in g).items())))


def launch(cmd, input_path, output, timeout, env):
    output.mkdir()
    with input_path.open("rb") as stdin, (output / "stdout").open("wb") as stdout, (output / "stderr").open("wb") as stderr:
        child = subprocess.Popen(cmd, cwd=output, stdin=stdin, stdout=stdout, stderr=stderr,
                                 env=os.environ | env, start_new_session=True)
        try:
            code = child.wait(timeout=timeout)
            expired = False
        except subprocess.TimeoutExpired:
            os.killpg(child.pid, signal.SIGKILL)
            code = child.wait()
            expired = True
    return dict(exit_code=code, watchdog_expired=expired, stdout_sha256=digest(output / "stdout"),
                stderr_bytes=(output / "stderr").stat().st_size)


def main(args):
    os.umask(0o077)
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    out = args.raw.resolve()
    out.mkdir(exist_ok=False)
    root = out / "panel"
    panel, reg = read_panel(args.payload, root)
    commands, versions = runtimes(args, root)
    sdk = args.durante / "dynamorio"
    drrun = sdk / "bin64/drrun"
    client = args.durante / "lib/libdurante.so"
    sdk_lib = sdk / "lib64/release/libdynamorio.so"
    upstream = json.loads((args.durante / "UPSTREAM.json").read_bytes())
    cases = []
    start = monotonic()
    for scale in args.scales:
        for row in panel["cases"]:
            if row["scale"] != scale:
                continue
            if monotonic() - start > args.max_seconds:
                raise TimeoutError("panel time allowance exhausted; partial raw logs retained")
            cmd, _, env, _ = commands[row["language"]]
            name = row["case"]
            n = launch(cmd, root / row["input"], out / (name + "-native"), args.timeout, env)
            destination = out / name
            instrument = [str(drrun), *FLAGS, "-c", str(client), "-outdir", str(destination),
                          "-rep_bytes", "-cpuid_profile", "x86-64-v2", "--", *cmd]
            d = launch(instrument, root / row["input"], destination, args.timeout, env)
            for result in (n, d):
                result["output_matches"] = result["stdout_sha256"] == row["stdout_sha256"]
            cases.append(dict(case=name, language=row["language"], input_sha256=row["input_sha256"],
                              program_sha256=row["program_sha256"], expected_stdout_sha256=row["stdout_sha256"],
                              native=n, durante=d, journal=check_journals(destination)))
    return dict(authority="diagnostic_only", panel_sha256=reg["panel_sha256"], payload_sha256=reg["payload_sha256"],
                upstream_commit=upstream["commit"], drrun_sha256=digest(drrun), client_sha256=digest(client),
                dynamorio_sha256=digest(sdk_lib), cpu_model=next(line.split(":", 1)[1].strip() for line in
                Path("/proc/cpuinfo").read_text().splitlines() if line.startswith("model name")),
                kernel=platform.release(), vm_versions=versions, timeout_seconds=args.timeout, scales=args.scales, cases=cases)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for item in ("payload", "durante", "java", "erlang", "pypy", "node", "raw", "output"):
        parser.add_argument("--" + item, type=Path, required=True)
    parser.add_argument("--pypy-lib", type=Path)
    parser.add_argument("--scales", nargs="+", choices=["short", "medium", "long"], default=["short"])
    parser.add_argument("--timeout", type=int, default=25)
    parser.add_argument("--max-seconds", type=int, default=840)
    args = parser.parse_args()
    args.output.write_text(json.dumps(main(args), indent=2, sort_keys=True) + "\n")
