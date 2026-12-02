"""Compile four managed solutions and verify the registered Dreaming panel."""
import argparse
import json
from pathlib import Path
from shutil import which
import subprocess
import tempfile

from panel import HERE, manifest, payloads


def verify(java, javac, erl, pypy, node):
    cases = list(payloads())
    registered = json.loads((HERE / "registration.json").read_bytes())
    if manifest(cases) != registered:
        raise ValueError("different source, input or expected output")
    if subprocess.check_output([pypy, "-c", "import sys; print(sys.implementation.name)"], text=True).strip() != "pypy":
        raise ValueError("expected the registered PyPy language")
    with tempfile.TemporaryDirectory() as tmp:
        build = Path(tmp)
        subprocess.run([javac, "--release", "17", "-d", build, HERE / "Main.java"], check=True)
        otp = [erl, "+S", "1:1", "+SDcpu", "1", "+SDio", "1", "-noshell"]
        compile_beam = ('[Dir] = init:get_plain_arguments(), '
                        'case compile:file("dreaming.erl", [report,{outdir,Dir}]) of '
                        '{ok,dreaming} -> halt(0); _ -> halt(1) end.')
        subprocess.run([*otp, "-eval", compile_beam, "-extra", build], cwd=HERE, check=True)
        programs = {"jvm": [java, "-XX:ActiveProcessorCount=1", "-XX:+UseSerialGC", "-Xmx512m", "-cp", build, "Main"],
                    "beam": [*otp, "-pa", build, "-s", "dreaming", "main", "-s", "erlang", "halt"],
                    "pypy": [pypy, HERE / "solve.py"], "js": [node, HERE / "solve.js"]}
        for language, command in programs.items():
            for name, raw, answer in cases:
                result = subprocess.run(command, input=raw, cwd=build, capture_output=True, timeout=90)
                if result.returncode or result.stdout != answer or result.stderr:
                    raise ValueError(f"{language}/{name} failed: {result.returncode}, "
                                     f"{result.stdout[:80]!r}, {result.stderr[:200]!r}")
                print(f"{language}/{name} {answer.decode().strip()}", flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for tool in ("java", "javac", "erl", "pypy", "node"):
        cli.add_argument("--" + tool, default="pypy3" if tool == "pypy" else tool)
    args = cli.parse_args()
    resolved = {}
    for key, name in vars(args).items():
        found = which(name)
        if not found:
            cli.error(f"missing {key}: {name}")
        resolved[key] = str(Path(found).absolute())
    verify(**resolved)
