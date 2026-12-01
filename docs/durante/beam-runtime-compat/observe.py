"""Exercise the same registered OTP bytecode on the packaged JIT and the OTP interpreter."""
import argparse
import ctypes
import gzip
import importlib.util
import io
import json
import os
from pathlib import Path
import platform
import resource
import shutil
import signal
import socket
import subprocess
import sys
import tarfile
import time

HERE = Path(__file__).resolve().parent
MANAGED = HERE.parent / "cloud-run-managed-clock"
sys.path.append(str(MANAGED))
from observe_durante import FLAGS, digest, read_panel

COLLECTOR_SHA256 = {
    "sealed": "c6819e11e3c2e7fb73f0c90564d36fec96b9d23b2a0b5e147e6bb8815682fe0a",
    "vendor": "671a6c0bfc58f19c9c73b04bab78e7fcba88214a9eb31acb6da49adaa2cac59b",
}
VENDOR_COMMIT = "41743068ef9070b6e04195bf7822c5ee513660ff"
CPUID = "x86-64-v2"
SCHEDULERS = ["+S", "1:1", "+SDcpu", "1", "+SDio", "1", "-noshell"]


def collector(path, package):
    if digest(path) != COLLECTOR_SHA256[package]:
        raise ValueError("requires collect.py from the selected package upstream commit")
    spec = importlib.util.spec_from_file_location("official_collector", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def invoke(argv, directory, stdin, env):
    directory.mkdir()
    with stdin.open("rb") as inp, (directory / "stdout").open("wb") as out, (directory / "stderr").open("wb") as err:
        proc = subprocess.Popen(argv, stdin=inp, stdout=out, stderr=err, cwd=directory,
                                env=env, start_new_session=True)
        expired = False
        try:
            code = proc.wait(timeout=45)
        except subprocess.TimeoutExpired:
            expired = True
            os.killpg(proc.pid, signal.SIGKILL)
            code = proc.wait()
    # The tracer follows fork/exec. Reap orphaned ordinary runtime helpers before collecting.
    deadline = time.monotonic() + 5
    while True:
        try:
            pid, _ = os.waitpid(-1, os.WNOHANG)
        except ChildProcessError:
            break
        if not pid:
            if time.monotonic() > deadline:
                raise RuntimeError("runtime helpers did not terminate")
            time.sleep(0.01)
    return dict(root_pid=proc.pid, returncode=code, watchdog=expired,
                stdout_sha256=digest(directory / "stdout"), stderr_size=(directory / "stderr").stat().st_size)


def compact(result):
    return {key: result[key] for key in ("valid", "complete", "reason", "process_count", "image_count", "instructions",
                                         "cpuid_profile", "quality") if key in result}


def write_archive(raw, archive, records):
    with archive.open("xb") as dest, gzip.GzipFile(filename="", mode="wb", fileobj=dest, mtime=0) as compressed:
        with tarfile.open(fileobj=compressed, mode="w|") as tar:
            for record in records:
                name = record["name"]
                paths = [raw / name / "stdout"]
                paths.extend(sorted((raw / name / "journal").glob("process-*.jsonl")))
                for path in paths:
                    content = path.read_bytes()
                    info = tarfile.TarInfo(str(path.relative_to(raw)))
                    info.size = len(content)
                    tar.addfile(info, io.BytesIO(content))


def study(args):
    # The outer unshare invocation sets the temporary UTS hostname.
    if socket.gethostname() != args.hostname:
        raise RuntimeError("requested hostname not active")
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    if ctypes.CDLL(None, use_errno=True).prctl(36, 1, 0, 0, 0) != 0:  # PR_SET_CHILD_SUBREAPER
        raise OSError(ctypes.get_errno(), "cannot reap runtime helpers")
    raw = args.raw.resolve()
    raw.mkdir(mode=0o700)
    root = raw / "panel"
    panel, reg = read_panel(args.payload, root)
    check = collector(args.collector, args.package)
    sdk = args.durante / "dynamorio"
    drrun = sdk / "bin64/drrun"
    client = args.durante / "lib/libdurante.so"
    compiled = raw / "erlang"
    shutil.copytree(args.erlang, compiled)
    bindir, = compiled.glob("erts-*/bin")
    shutil.copy2(args.interpreter, bindir / "beam.emu")
    launcher = bindir / "erlexec"
    original = json.loads((MANAGED / "durante-observations.json").read_bytes())
    fixed = {"client_sha256": digest(client), "drrun_sha256": digest(drrun),
             "dynamorio_sha256": digest(sdk / "lib64/release/libdynamorio.so")}
    upstream = json.loads((args.durante / "UPSTREAM.json").read_bytes())
    if args.package == "sealed":
        if upstream["commit"] != original["upstream_commit"] or any(original[k] != v for k, v in fixed.items()):
            raise ValueError("meter differs from the previous 60-case study")
    else:
        provenance = json.loads((sdk / ".durante-runtime.json").read_bytes())
        expected_patches = upstream["files"]
        enrolled_core = json.loads((HERE / "build-provenance.json").read_bytes())["vendor_core"]
        inputs = provenance["inputs"]
        if (upstream["commit"] != VENDOR_COMMIT or inputs != enrolled_core
                or inputs["patch_sha256"] != expected_patches["toolkit/patches/dynamorio-vfork-lifetime.patch"]
                or inputs["code_replay_patch_sha256"] != expected_patches["toolkit/patches/dynamorio-code-replay.patch"]
                or fixed["dynamorio_sha256"] != provenance["artifacts"]["lib64/release/libdynamorio.so"]):
            raise ValueError("runtime does not match the vendor core build inputs")
    otp = original["vm_versions"]["beam"]
    if digest(launcher) != otp["launcher_sha256"] or digest(bindir / "beam.smp") != otp["executable_sha256"]:
        raise ValueError("changed packaged baseline")
    suites = [r for r in panel["cases"] if r["language"] == "beam"]
    env = os.environ | dict(ROOTDIR=str(compiled), BINDIR=str(bindir), EMU="beam", PROGNAME="erl",
                            ERL_CRASH_DUMP="/dev/null")
    flavors = {}
    observations = []
    for flavor in ("jit", "emu"):
        options = [] if flavor == "jit" else ["-emu_flavor", "emu"]
        prefix = [launcher, *options, *SCHEDULERS]
        version = subprocess.check_output([*prefix, "-eval",
            'io:format("~s~n~p~n",[erlang:system_info(system_version),erlang:system_info(emu_flavor)]),halt().'],
            env=env, text=True, timeout=20).splitlines()
        if version[-1] != flavor:
            raise ValueError("unexpected emulator flavor")
        emulator = bindir / ("beam.smp" if flavor == "jit" else "beam.emu")
        flavors[flavor] = dict(version=version[0], executable_sha256=digest(emulator))
        for case in suites:
            args_run = [*prefix, "-pa", str(root / "bin"), "-s", "vm_suite", "main", "-s", "erlang", "halt"]
            for variant in ("native", "metered"):
                name = f"{flavor}-{case['case']}-{variant}"
                dest = raw / name
                if variant == "metered":
                    journal = dest / "journal"
                    # The client creates its report files in the supplied directory.
                    journal.mkdir(parents=True)
                    trial_dir = dest / "io"
                    command = [drrun, *FLAGS, "-c", client, "-outdir", journal, "-rep_bytes",
                               "-cpuid_profile", CPUID, "--", *args_run]
                else:
                    dest.mkdir()
                    trial_dir = dest / "io"
                    command = args_run
                run = invoke(command, trial_dir, root / case["input"], env)
                shutil.copyfile(trial_dir / "stdout", dest / "stdout")
                measured = compact(check.collect(journal, run["root_pid"])) if variant == "metered" else None
                run.update(name=name, case=case["case"], flavor=flavor, variant=variant,
                           input_sha256=case["input_sha256"], program_sha256=case["program_sha256"],
                           expected_sha256=case["stdout_sha256"], accounting=measured)
                observations.append(run)
    write_archive(raw, args.archive, observations)
    return dict(hostname=socket.gethostname(), uts_inode=os.stat("/proc/self/ns/uts").st_ino,
                kernel=platform.release(), cpu_model=next(line.split(":", 1)[1].strip() for line in
                Path("/proc/cpuinfo").read_text().splitlines() if line.startswith("model name")),
                flavors=flavors, cpuid_profile=CPUID, collector_sha256=COLLECTOR_SHA256[args.package],
                source_commit=upstream["commit"], panel_sha256=reg["panel_sha256"], payload_sha256=reg["payload_sha256"],
                archive_sha256=digest(args.archive), records=observations, **fixed)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for arg in ("payload", "durante", "erlang", "interpreter", "collector", "raw", "archive", "output"):
        cli.add_argument("--" + arg, type=lambda p: Path(p).resolve(), required=True)
    cli.add_argument("--hostname", choices=["beam-study", "beam-study.invalid"], required=True)
    cli.add_argument("--package", choices=("sealed", "vendor"), default="sealed")
    args = cli.parse_args()
    os.umask(0o077)
    args.output.write_text(json.dumps(study(args), indent=2, sort_keys=True) + "\n")
