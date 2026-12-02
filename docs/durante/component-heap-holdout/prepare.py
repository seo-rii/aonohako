"""Reproduce the content-addressed eight-case input archive from Durante."""
import argparse
import json
from pathlib import Path
import subprocess
from types import ModuleType
import sys

import packet

CORPUS = "6362c6ef6aada323044b6c6e91839e9e494ecc2f"


def prepare(repo, dest):
    def source(path):
        return subprocess.check_output(["git", "-C", repo, "show", CORPUS + ":" + path])
    # Execute the pinned generator, regardless of the working tree checkout.
    corpus = ModuleType("pinned_contest_problems")
    exec(compile(source("tests/contest/problems.py"), "tests/contest/problems.py", "exec"), corpus.__dict__)
    cases = {}
    for tier in ("lite", "full"):
        data = corpus.generate("dijkstra_heap", tier)
        answer = corpus.reference("dijkstra_heap", data).encode()
        for family, file in (("jvm", "Main.java"), ("js", "sol.js"), ("beam", "sol.erl"), ("pypy", "sol.py")):
            language, name, entry = packet.LANGUAGES[family]
            cases[f"{family}-dijkstra-heap-{tier}"] = dict(
                language=language, source_name=name, entry_point=entry,
                program=source("tests/contest/dijkstra/" + file), input=data, expected=answer)
    packet.write_packet(cases, dest)
    return cases


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("durante", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    prepare(args.durante, args.output)
    print(packet.digest(args.output.read_bytes()))
