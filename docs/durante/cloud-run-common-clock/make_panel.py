"""Build identical contestant artifacts, inputs and independent answers for every host."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import runpy
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
SOURCE = "e9d7095b969c307247757448199815542f7e39f5"
FLAGS = ["-std=c++20", "-O2", "-static", "-s", "-Wl,--build-id=none"]
CPP = {
    "frontier": "24db172a314ab5eca56f2a5251cd44314ec805fd4f51b170fe7d9f0a48753ede",
    "bundles": "2cf1597ad21c7855d1c990f821b5e12e138e4edb5e2fed2544094b41b6555c20",
    "residue": "cce5b02b3bc7c1eb0364b5423e8331d76ae9a460704f55bb2b62bd91a65ebb9b",
    "rmq-tree": "63edc29bbe32ad880c4facf18d561da46a4e68b3cf4551b41a9071ef5821dcc1",
    "rmq-table": "e2a610213d9b6d5fee9be7063f0381fba062ddec34de8a7dfc8a7b0c023eaeb7",
    "paths-heap": "3329d2981760ac275e2ffd17ed4ddc22b409fb6046b7bd05703510602597a091",
    "paths-dial": "102fd8cf4ba07043d07e644d2c79f8a06ffdd2bcbb191f1bad75c0b13f92a57b",
}
MASK = (1 << 64) - 1


def tracked(name):
    return subprocess.check_output(["git", "-C", REPO, "show", f"{SOURCE}:{name}"])


def checksum(iterations, seed):
    a, b = 6364136223846793005, 1442695040888963407
    while iterations:
        if iterations & 1:
            seed = (a * seed + b) & MASK
        a, b = a * a & MASK, (a + 1) * b & MASK
        iterations >>= 1
    return seed


def coin_answer(target, coins):
    # Breadth-first by count, propagating all reachable sums in a bitset.
    goal = 1 << target
    mask = 2 * goal - 1
    level = seen = 1
    depth = 0
    while level:
        if level & goal:
            return depth
        following = 0
        for coin in coins:
            following |= level << coin
        level = following & mask & ~seen
        seen |= level
        depth += 1
    return -1


def build(output, existing_bin=None):
    out = output.resolve()
    (out / "bin").mkdir(parents=True, exist_ok=True)
    (out / "src").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as temp:
        tmp = Path(temp)
        oracle = tmp / "oracle.py"
        judge = "docs/durante/gce-qualified-judge"
        oracle.write_bytes(tracked(judge + "/corpus.py"))
        algorithms = runpy.run_path(str(oracle))["ORACLES"]
        if existing_bin:
            for solver in CPP:
                shutil.copy2(existing_bin / solver, out / "bin" / solver)
        else:
            for file in ("coins.hpp", "bundles.cpp", "residue.cpp"):
                (tmp / file).write_bytes(tracked("docs/durante/gce-v13-coin-pilot/" + file))
            (tmp / "frontier.cpp").write_bytes(tracked("docs/durante/gce-v13-coin-live/frontier.cpp"))
            for solver in ("frontier", "bundles", "residue"):
                subprocess.run(["g++-12", *FLAGS, tmp / (solver + ".cpp"), "-o", out / "bin" / solver], check=True)
            (tmp / "generator.hpp").write_bytes(tracked(judge + "/corpus/generator.hpp"))
            for source, solvers in (("range_min", ("rmq-tree", "rmq-table")),
                                    ("shortest_paths", ("paths-heap", "paths-dial"))):
                src = tmp / (source + ".cpp")
                src.write_bytes(tracked(f"{judge}/corpus/{source}.cpp"))
                for idx, solver in enumerate(solvers, 1):
                    subprocess.run(["g++-12", *FLAGS, "-march=x86-64-v2", f"-DSOLUTION={idx}", src,
                                    "-o", out / "bin" / solver], check=True)
    for solver, digest in CPP.items():
        if sha256((out / "bin" / solver).read_bytes()).hexdigest() != digest:
            raise ValueError(f"rebuild of {solver} differs from the fixed executable")
    subprocess.run(["g++-12", *FLAGS, "-march=x86-64-v2", HERE / "partition_sum.cpp",
                    "-o", out / "bin" / "partition-sum"], check=True)
    (out / "src/sort.py").write_bytes(tracked("internal/durante/reference/fixtures/runtime/sort.py"))
    files = {p.relative_to(out).as_posix(): sha256(p.read_bytes()).hexdigest()
             for folder in ("bin", "src") for p in sorted((out / folder).iterdir())}
    rows = []

    def add(label, problem, solver, stdin, answer, language="CPP20"):
        cmd = ["bin/" + solver] if language == "CPP20" else [
            "/usr/bin/python3" if language == "PYTHON3" else "/usr/bin/pypy3", "src/sort.py"]
        gold = f"{answer}\n"
        rows.append(dict(case=label + "-" + solver, problem=problem, solver=solver, language=language,
                         command=cmd, stdin=stdin, expected_stdout=gold, program_sha256=files[cmd[-1]],
                         input_sha256=sha256(stdin.encode()).hexdigest(), stdout_sha256=sha256(gold.encode()).hexdigest()))

    for label, target, coins in (("coprime", 119993, (1, 7, 41, 113, 487, 887)),
                                 ("long", 873241, (1, 11, 77, 991, 8603, 9001))):
        stdin = f"{target} {len(coins)}\n" + " ".join(map(str, coins)) + "\n"
        answer = coin_answer(target, coins)
        for solver in ("frontier", "bundles", "residue"):
            add(label, "minimum-coins", solver, stdin, answer)
    for label, prob, solvers, params in (
            ("short", "range_min", ("rmq-tree", "rmq-table"), (20011, 104739, 3, 97, 893011)),
            ("broad", "range_min", ("rmq-tree", "rmq-table"), (101119, 503979, 255, 7609, 501219)),
            ("sparse", "shortest_paths", ("paths-heap", "paths-dial"), (12479, 51919, 19, 319191)),
            ("dense", "shortest_paths", ("paths-heap", "paths-dial"), (42013, 319943, 43, 128013))):
        stdout = algorithms[prob](*params)
        for solver in solvers:
            add(label, prob, solver, " ".join(map(str, params)) + "\n", stdout)
    for label, n in (("historic", 65536), ("large", 524288)):
        # The affine generator permutes the residues for a power-of-two n.
        gold = (n * (n + 1) * (2 * n + 1) // 6) & MASK
        for lang in ("PYTHON3", "PYPY3"):
            add(label, "perm-sort", lang.lower(), f"{n}\n", gold, lang)
    iterations, seed = 12000000, 78719
    gold = (checksum(iterations, seed) + checksum(iterations, seed + 1)) & MASK
    for workers in (0, 2):
        add(f"workers{workers}", "partition-sum", "partition-sum", f"{workers} {iterations} {seed}\n", gold)
    panel = dict(files=files, cases=rows)
    (out / "panel.json").write_text(json.dumps(panel, sort_keys=True, indent=2) + "\n")
    return panel


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--existing-bin", type=Path)
    args = parser.parse_args()
    build(args.output, args.existing_bin)
