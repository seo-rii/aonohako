"""Measure an enrolled submission with Linux wait4 on a pinned logical CPU."""
import argparse
from hashlib import sha256
from http.server import HTTPServer
import json
import os
from pathlib import Path
import platform
import signal
import subprocess
import tempfile
import time
from uuid import uuid4

from managed_guest import runtime_commands
from native_guest import Handler, checked_path, file_sha, timed_out


def schedule(names, repetitions):
    return [(key, rep) for rep in range(repetitions)
            for key in sorted(names, key=lambda name: sha256(f"managed-milan/{rep}/{name}".encode()).digest())]


class Panel:
    def __init__(self, root):
        self.root = root.resolve()
        allowed = sorted(os.sched_getaffinity(0))
        os.sched_setaffinity(0, {allowed[0]})
        if sorted(os.sched_getaffinity(0)) != [allowed[0]]:
            raise ValueError("failed to pin guest")
        manifest = json.loads((root / "panel.json").read_bytes())
        for name, digest in manifest["files"].items():
            if file_sha(checked_path(self.root, name)) != digest:
                raise ValueError(f"changed payload file {name}")
        commands = runtime_commands(self.root)
        argv, version_cmd, executable, _ = commands["beam"]
        argv[argv.index("vm_suite")] = "managed_panel"
        commands["beam"] = (argv, version_cmd, executable, "bin/managed_panel.beam")
        versions = {k: subprocess.check_output(v[1], stderr=subprocess.STDOUT, text=True).strip()
                    for k, v in commands.items()}
        runtime = {k: file_sha(v[2]) for k, v in commands.items()}
        self.cases = {}
        for case in manifest["cases"]:
            lang, name = case["language"], case["case"]
            argv, _, _, target = commands[lang]
            data = checked_path(self.root, case["input"]).read_bytes()
            expected = checked_path(self.root, case["expected"]).read_bytes()
            if (name in self.cases or sha256(data).hexdigest() != case["input_sha256"]
                    or sha256(expected).hexdigest() != case["stdout_sha256"]
                    or file_sha(checked_path(self.root, target)) != case["program_sha256"]):
                raise ValueError(f"unregistered program or data for {name}")
            self.cases[name] = (argv, data, expected, case)
        model = next(line.partition(":")[2].strip() for line in Path("/proc/cpuinfo").read_text().splitlines()
                     if line.startswith("model name"))
        self.ordinal = 0
        self.identity = dict(instance_uuid=str(uuid4()), service=os.environ.get("K_SERVICE", ""),
                             revision=os.environ.get("K_REVISION", ""), kernel=platform.release(),
                             cpu_model=model, available_affinity=allowed, affinity=[allowed[0]],
                             runtime_sha256=runtime, runtime_versions=versions,
                             panel_sha256=file_sha(root / "panel.json"), guest_sha256=file_sha(Path(__file__)),
                             accounting="linux_wait4_child_user_plus_system_us")

    def run(self, key, rep):
        argv, input_bytes, expected, case = self.cases[key]
        with tempfile.TemporaryFile() as inp, tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
            inp.write(input_bytes)
            inp.seek(0)
            start = time.monotonic_ns()
            child = subprocess.Popen(argv, cwd=self.root, stdin=inp, stdout=out, stderr=err, start_new_session=True)
            try:
                signal.alarm(60)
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
            elapsed = time.monotonic_ns() - start
            child.returncode = os.waitstatus_to_exitcode(status)
            out.seek(0)
            stdout = out.read()
            if child.returncode or err.tell() or stdout != expected:
                raise RuntimeError(f"{key} produced unexpected output or exit {child.returncode}")
        user_ns = round(usage.ru_utime * 1_000_000) * 1000
        system_ns = round(usage.ru_stime * 1_000_000) * 1000
        self.ordinal += 1
        return dict(case=key, rep=rep, ordinal=self.ordinal, program_sha256=case["program_sha256"],
                    executable_sha256=self.identity["runtime_sha256"][case["language"]],
                    input_sha256=case["input_sha256"], stdout_sha256=sha256(stdout).hexdigest(),
                    stdout=stdout.decode("ascii"), user_ns=user_ns, system_ns=system_ns,
                    cpu_ns=user_ns+system_ns, elapsed_ns=elapsed, returncode=child.returncode, **self.identity)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, required=True)
    cli.add_argument("--batch", choices=["gce"])
    cli.add_argument("--out", type=Path)
    args = cli.parse_args()
    panel = Panel(args.root)
    signal.signal(signal.SIGALRM, timed_out)
    if args.batch:
        if args.out is None or panel.identity["affinity"] != [1]:
            raise ValueError("GCE batch requires an output directory and CPU 1")
        args.out.mkdir(exist_ok=True, parents=True)
        with (args.out / "identity.json").open("x") as identity:
            json.dump(panel.identity, identity, sort_keys=True)
        with (args.out / "trials.jsonl").open("x") as journal:
            for key, rep in schedule(panel.cases, 7):
                journal.write(json.dumps(panel.run(key, rep), sort_keys=True) + "\n")
    else:
        with HTTPServer(("0.0.0.0", int(os.environ.get("PORT","8080"))), Handler) as server:
            server.panel = panel
            server.serve_forever()
