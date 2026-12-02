"""Generate the two heap graphs and LCS input for two native-language submissions."""
import argparse
from pathlib import Path
import subprocess
from types import ModuleType

import packet


CORPUS = "6362c6ef6aada323044b6c6e91839e9e494ecc2f"


def prepare(repo, output):
    def source(path):
        return subprocess.check_output(["git", "-C", repo, "show", CORPUS + ":" + path])
    corpus = ModuleType("pinned_contest_problems")
    exec(compile(source("tests/contest/problems.py"), "tests/contest/problems.py", "exec"), corpus.__dict__)
    cases = {}
    for problem, tier in (("dijkstra_heap", "lite"), ("dijkstra_heap", "full"), ("lcs", "full")):
        data = corpus.generate(problem, tier)
        expected = corpus.reference(problem, data).encode()
        folder = corpus.VARIANTS.get(problem, problem)
        for family, file in (("cpp", "sol.cpp"), ("rust", "sol.rs")):
            language, filename, entry = packet.LANGUAGES[family]
            case_id = f"{family}-{problem.replace('_', '-')}-{tier}"
            cases[case_id] = dict(language=language, source_name=filename, entry_point=entry,
                                  program=source(f"tests/contest/{folder}/{file}"), input=data, expected=expected)
    assert set(cases) == packet.CASES
    packet.write_packet(cases, output)
    return cases


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("durante", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    prepare(args.durante, args.output)
    print(packet.digest(args.output.read_bytes()))
