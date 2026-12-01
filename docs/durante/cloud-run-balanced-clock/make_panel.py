"""Build fresh untrained programs/inputs and independent expected answers for the cohort clock."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import runpy
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
COMMON = HERE.parent / "cloud-run-common-clock"
previous = runpy.run_path(str(COMMON / "make_panel.py"))


def numbers(seed):
    while True:
        seed = (seed * 1664525 + 1013904223) & 0xffffffff
        yield seed


def lis_answer(count, alphabet, seed):
    # Prefix maximum tree keyed by value, querying strictly smaller predecessors.
    tree = [0] * (alphabet + 1)
    stream = numbers(seed)
    best = 0
    for _ in range(count):
        index = (next(stream) >> 8) % alphabet
        end = index
        prefix = 0
        while end:
            prefix = max(prefix, tree[end])
            end &= end - 1
        value = prefix + 1
        best = max(best, value)
        index += 1
        while index <= alphabet:
            tree[index] = max(tree[index], value)
            index += index & -index
    return best


def interval_answer(n, horizon, span, seed):
    # Traverse discrete start coordinates backwards instead of sorting by finish time.
    begin = [[] for _ in range(horizon)]
    gen = numbers(seed)
    for _ in range(n):
        start = (next(gen) >> 5) % horizon
        end = start + 1 + (next(gen) >> 5) % span
        weight = 1 + (next(gen) >> 5) % 1000
        begin[start].append((end, weight))
    best = [0] * (horizon + span + 1)
    for t in reversed(range(horizon)):
        best[t] = best[t+1]
        for end, weight in begin[t]:
            best[t] = max(best[t], weight + best[end])
    return best[0]


def build(out, common_bin=None):
    out = out.resolve()
    with tempfile.TemporaryDirectory() as tmp:
        temp = Path(tmp)
        historical = previous["build"](temp, common_bin)
        for dir_name in ("bin", "src"):
            shutil.copytree(temp / dir_name, out / dir_name, dirs_exist_ok=True)
        source = previous["tracked"]
        intro = "docs/durante/gce-qualified-judge"
        (temp / "inversions.cpp").write_bytes(source(intro + "/corpus/inversions.cpp"))
        (temp / "generator.hpp").write_bytes(source(intro + "/corpus/generator.hpp"))
        (temp / "oracle.py").write_bytes(source(intro + "/corpus.py"))
        verify = runpy.run_path(str(temp / "oracle.py"))["ORACLES"]
        flags = ["g++-12", *previous["FLAGS"], "-march=x86-64-v2"]
        subprocess.run([*flags, "-DSOLUTION=2", temp / "inversions.cpp", "-o", out/"bin/inversions"], check=True)
        subprocess.run([*flags, HERE/"intervals.cpp", "-o", out/"bin/intervals"], check=True)
    shutil.copy2(HERE/"lis.py", out/"src/lis.py")
    files = {p.relative_to(out).as_posix(): sha256(p.read_bytes()).hexdigest()
             for d in ("bin","src") for p in sorted((out/d).iterdir())}
    cases = []
    def add(label, problem, solver, stdin, answer, language="CPP20"):
        command = ["bin/"+solver] if language == "CPP20" else [
            "/usr/bin/python3" if language == "PYTHON3" else "/usr/bin/pypy3", "src/"+solver+".py"]
        gold = f"{answer}\n"
        cases.append(dict(case=label+"-"+solver+"-"+language.lower(), problem=problem, solver=solver,
                          language=language, command=command, stdin=stdin, expected_stdout=gold,
                          program_sha256=files[command[-1]], input_sha256=sha256(stdin.encode()).hexdigest(),
                          stdout_sha256=sha256(gold.encode()).hexdigest()))
    def line(*args):
        return " ".join(map(str, args)) + "\n"
    target, coins = 500017, (1, 13, 49, 163, 1687, 7013, 11131)
    for solver in ("frontier", "residue", "bundles"):
        add("varied", "minimum-coins", solver, line(target,len(coins))+line(*coins),previous["coin_answer"](target,coins))
    for prob, solvers, params in (
        ("range_min", ("rmq-tree", "rmq-table"), (77243, 394721, 211, 2197, 7311823)),
        ("shortest_paths", ("paths-heap", "paths-dial"), (30493, 215447, 51, 1258033)),
        ("inversions", ("inversions",), (93, 3191, 7331, 120391))):
        gold = verify[prob](*params)
        for solver in solvers:
            add("held",prob,solver,line(*params),gold)
    for size in (32768, 1048576):
        gold = (size * (size + 1) * (2 * size + 1) // 6) & previous["MASK"]
        for lang in ("PYTHON3","PYPY3"):
            add(str(size),"perm-sort","sort",line(size),gold,lang)
    for p in ((44717, 511, 1661), (194491, 65521, 17539)):
        gold = lis_answer(*p)
        for lang in ("PYTHON3","PYPY3"):
            add(str(p[0]),"longest-increasing-subsequence","lis",line(*p),gold,lang)
    it,seed = 17651513, 128019
    gold = (previous["checksum"](it,seed)+previous["checksum"](it,seed+1)) & previous["MASK"]
    for workers in (0,2):
        add(str(workers),"partition-sum","partition-sum",line(workers,it,seed),gold)
    for params in ((53779, 23173, 39, 718219), (294317, 78791, 151, 927111)):
        add(str(params[0]),"weighted-intervals","intervals",line(*params),interval_answer(*params))
    old = {row["input_sha256"] for row in historical["cases"]}
    if len(cases) != 20 or any(row["input_sha256"] in old for row in cases):
        raise ValueError("expected twenty fresh program/input cells")
    panel=dict(cases=cases,files=files)
    (out/"panel.json").write_text(json.dumps(panel,sort_keys=True,indent=2)+"\n")
    return panel


if __name__ == "__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("output",type=Path)
    cli.add_argument("--common-bin",type=Path)
    a=cli.parse_args()
    build(a.output,a.common_bin)
