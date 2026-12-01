"""Run one enrolled four-runtime panel through the common Linux wait4 clock."""
import argparse
from hashlib import sha256
from http.server import HTTPServer
import json
import os
from pathlib import Path
import platform
import signal
import subprocess
from uuid import uuid4

from native_guest import Handler, Panel as NativePanel, checked_path, file_sha, timed_out

RUNTIME = Path("/tmp/clock-runtime")
ERLANG = RUNTIME / "erlang"


def runtime_commands(root):
    erts, = sorted(ERLANG.glob("erts-*/bin"))
    os.environ.update(ROOTDIR=str(ERLANG), BINDIR=str(erts), EMU="beam", PROGNAME="erl")
    java = "/usr/bin/java"
    pypy = "/usr/bin/pypy3"
    node = str(RUNTIME / "node/bin/node")
    erl = str(erts / "erlexec")
    erl_flags = ["+S", "1:1", "+SDcpu", "1", "+SDio", "1", "-noshell"]
    return {
        "jvm": ([java, "-XX:ActiveProcessorCount=1", "-XX:+UseSerialGC", "-Xmx512m",
                 "-cp", str(root / "bin"), "Main"],
                [java, "-version"], Path(java).resolve(), "bin/Main.class"),
        "beam": ([erl, *erl_flags, "-pa", str(root / "bin"), "-s", "vm_suite", "main", "-s", "erlang", "halt"],
                 [erl, *erl_flags, "-eval", 'io:format("~s~n",[erlang:system_info(system_version)]),halt().'],
                 erts / "beam.smp", "bin/vm_suite.beam"),
        "pypy": ([pypy, str(root / "src/solve.py")], [pypy, "--version"], Path(pypy).resolve(), "src/solve.py"),
        "js": ([node, str(root / "src/solve.js")], [node, "--version"], Path(node), "src/solve.js"),
    }


class ManagedPanel(NativePanel):
    def __init__(self, root):
        self.root = root.resolve()
        self.ordinal = 0
        self.cases = {}
        raw = (self.root / "panel.json").read_bytes()
        panel = json.loads(raw)
        for name, digest in panel["files"].items():
            if file_sha(checked_path(self.root, name)) != digest:
                raise ValueError(f"changed enrolled file {name}")
        commands = runtime_commands(self.root)
        versions = {}
        binaries = {}
        for language, (_, version, executable, _) in commands.items():
            versions[language] = subprocess.check_output(version, stderr=subprocess.STDOUT, text=True).strip()
            binaries[language] = file_sha(executable)
        for row in panel["cases"]:
            language = row["language"]
            argv, _, _, target = commands[language]
            stdin = checked_path(self.root, row["input"]).read_bytes()
            if (row["case"] in self.cases or panel["files"][target] != row["program_sha256"]
                    or sha256(stdin).hexdigest() != row["input_sha256"]
                    or sha256(row["expected_stdout"].encode()).hexdigest() != row["stdout_sha256"]):
                raise ValueError(f"inconsistent registered case {row['case']}")
            self.cases[row["case"]] = (argv, stdin, row, binaries[language])
        cpu_model = next(line.partition(":")[2].strip() for line in Path("/proc/cpuinfo").read_text().splitlines()
                         if line.startswith("model name"))
        self.identity = dict(instance_uuid=str(uuid4()), service=os.environ.get("K_SERVICE", ""),
                             revision=os.environ.get("K_REVISION", ""), kernel=platform.release(),
                             cpu_model=cpu_model, affinity=sorted(os.sched_getaffinity(0)),
                             panel_sha256=sha256(raw).hexdigest(), guest_sha256=file_sha(Path(__file__)),
                             native_guest_sha256=file_sha(self.root / "native_guest.py"),
                             runtime_sha256=binaries, runtime_versions=versions,
                             accounting="linux_wait4_child_user_plus_system_us")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, required=True)
    args = cli.parse_args()
    panel = ManagedPanel(args.root)
    signal.signal(signal.SIGALRM, timed_out)
    with HTTPServer(("0.0.0.0", int(os.environ.get("PORT", "8080"))), Handler) as server:
        server.panel = panel
        server.serve_forever()
