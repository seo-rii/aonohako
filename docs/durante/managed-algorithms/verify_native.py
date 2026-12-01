"""Compile the JVM/OTP programs and check all 24 registered native outputs."""
import argparse
from pathlib import Path
from shutil import which
import subprocess
import tempfile

from panel import HERE, registered


def verify(java, javac, erl, pypy, node):
    tools = []
    for program in (java, javac, erl, pypy, node):
        executable = which(program)
        if executable is None:
            raise FileNotFoundError(f"tool not found: {program}")
        tools.append(Path(executable).absolute())
    java, javac, erl, pypy, node = tools
    manifest, payloads = registered()
    data = {(p, s): (input_bytes, expected) for p, s, input_bytes, expected in payloads}
    implementation = subprocess.check_output([pypy, "-c", "import sys; print(sys.implementation.name)"], text=True)
    if implementation.strip() != "pypy":
        raise ValueError("--pypy must run PyPy")
    with tempfile.TemporaryDirectory() as folder:
        build = Path(folder)
        subprocess.run([javac, "--release", "17", "-d", build, HERE/"Main.java"], check=True)
        erlang = [erl, "+S", "1:1", "+A", "1", "-noshell"]
        compile_beam = ('[Dir] = init:get_plain_arguments(), '
                        'case compile:file("managed_panel.erl", [report, {outdir, Dir}]) of '
                        '{ok, managed_panel} -> halt(0); _ -> halt(1) end.')
        subprocess.run([*erlang, "-eval", compile_beam, "-extra", build], cwd=HERE, check=True)
        commands = {"jvm": [java, "-cp", build, "Main"],
                    "beam": [*erlang, "-pa", build, "-eval", "managed_panel:main(), halt()."],
                    "pypy": [pypy, HERE/"solve.py"], "js": [node, HERE/"solve.js"]}
        for target in manifest["targets"]:
            case = target["case"]
            input_bytes, expected = data[target["problem"], target["scale"]]
            result = subprocess.run(commands[target["language"]], input=input_bytes, capture_output=True,
                                    cwd=build, timeout=90)
            if result.returncode or result.stdout != expected:
                raise RuntimeError(f"{case} failed, exit {result.returncode}, "
                                   f"stdout {result.stdout[:80]!r}, stderr {result.stderr[:240]!r}")
            print(f"{case}: OK", flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for tool in ("java", "javac", "erl", "pypy", "node"):
        cli.add_argument("--"+tool, default="pypy3" if tool == "pypy" else tool)
    verify(**vars(cli.parse_args()))
