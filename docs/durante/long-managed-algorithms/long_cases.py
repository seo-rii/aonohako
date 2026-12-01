"""Export longer instances for four unchanged managed algorithm submissions."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import random
import sys
import tarfile

HERE = Path(__file__).resolve().parent
SHORT = HERE.parent / "managed-algorithms"
ARCHIVE = HERE.parent / "new-algorithm-milan/panel.tar.gz"
ARCHIVE_SHA256 = "d1585ef6c03497984a24456593a9b6dc7315a741ed69defe30b3044a4dde2012"
sys.path.insert(0, str(SHORT))
from panel import graph_case, subset_answer

PROGRAMS = {"jvm": "bin/Main.class", "beam": "bin/managed_panel.beam",
            "pypy": "src/solve.py", "js": "src/solve.js"}


def subset_input(count, stride, query_count, seed):
    rng = random.Random(seed)
    units = [2, 2, 3] + [rng.randint(2, 14) for _ in range(count - 3)]
    normalized_capacity = sum(units)
    capacity = normalized_capacity * stride
    weights = [u * stride for u in units] + [0, capacity + 1]
    rng.shuffle(weights)
    # Query both sides of the lattice and of the capacity cutoff.
    queries = [0, 1, stride, 2 * stride, capacity - stride, capacity, capacity + 1]
    for i in range(query_count - len(queries)):
        value = rng.randrange(normalized_capacity + 1) * stride
        queries.append(value if i % 2 else value + rng.randint(1, stride - 1))
    # Dividing by the common factor preserves reachability for divisible queries.
    # Each positive accepted item raises the reachable maximum until it reaches capacity.
    eligible = [q for q in queries if q <= capacity and q % stride == 0]
    flags = iter(subset_answer(normalized_capacity, units, [q // stride for q in eligible]))
    answer = "".join(next(flags) if q <= capacity and q % stride == 0 else "0" for q in queries)
    text = f"bits {capacity} {len(weights)} {len(queries)}\n"
    text += " ".join(map(str, weights)) + "\n" + " ".join(map(str, queries)) + "\n"
    return text.encode("ascii"), (answer + "\n").encode("ascii")


def euler_input(batches, lower, upper, seed):
    rng = random.Random(seed)
    chunks, answers = [], []
    for _ in range(batches):
        # Each call builds new edges and independently verifies each trail by construction.
        text, answer = graph_case(rng.randint(lower, upper), rng)
        lines = text.splitlines(keepends=True)
        group = []
        index = 1
        for flag in answer.splitlines(keepends=True):
            _, edges = map(int, lines[index].split())
            end = index + edges + 1
            group.append(("".join(lines[index:end]), flag))
            index = end
        if index != len(lines):
            raise ValueError("graph record count changed")
        rng.shuffle(group)
        for graph, flag in group:
            chunks.append(graph)
            answers.append(flag)
    text = f"euler {len(chunks)}\n" + "".join(chunks)
    return text.encode("ascii"), "".join(answers).encode("ascii")


def build():
    if sha256(ARCHIVE.read_bytes()).hexdigest() != ARCHIVE_SHA256:
        raise ValueError("different sealed submission archive")
    with tarfile.open(ARCHIVE) as source:
        programs = {name: source.extractfile(path).read() for name, path in PROGRAMS.items()}
    payloads = {"subset-sum": subset_input(2048, 1024, 1024, 2026120209),
                "euler-trail": euler_input(132, 768, 1152, 2026120210)}
    targets = []
    for problem, (data, output) in payloads.items():
        for runtime, binary in programs.items():
            targets.append(dict(case=f"{runtime}-{problem}-extended", runtime=runtime, problem=problem,
                                program=PROGRAMS[runtime], program_sha256=sha256(binary).hexdigest(),
                                input=f"inputs/{problem}.in", input_sha256=sha256(data).hexdigest(),
                                expected=f"inputs/{problem}.out", stdout_sha256=sha256(output).hexdigest()))
    return dict(archive_sha256=ARCHIVE_SHA256, targets=targets), programs, payloads


def registered():
    result = build()
    if result[0] != json.loads((HERE / "registration.json").read_bytes()):
        raise ValueError("source, generated input or oracle output differs from registration")
    return result


def export(destination):
    manifest, programs, payloads = registered()
    destination.mkdir(parents=True)
    (destination / "inputs").mkdir()
    for lang, data in programs.items():
        path = destination / PROGRAMS[lang]
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(data)
    for problem, (data, expected) in payloads.items():
        (destination / "inputs" / f"{problem}.in").write_bytes(data)
        (destination / "inputs" / f"{problem}.out").write_bytes(expected)
    (destination / "registration.json").write_text(json.dumps(manifest, sort_keys=True, indent=2) + "\n")
    return manifest


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--export", required=True, type=Path, help="new directory for inputs, expected output and programs")
    export(cli.parse_args().export)
