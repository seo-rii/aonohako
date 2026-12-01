"""Generate the managed-runtime bitset and undirected Euler-trail targets."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import random
import shutil

HERE = Path(__file__).resolve().parent
SOURCES = {"jvm": "Main.java", "beam": "managed_panel.erl", "pypy": "solve.py", "js": "solve.js"}


def subset_answer(capacity, weights, queries):
    # Descending scalar DP uses each item at most once.
    reachable = bytearray(capacity + 1)
    reachable[0] = 1
    for weight in weights:
        for target in range(capacity, weight - 1, -1):
            if reachable[target - weight]:
                reachable[target] = 1
    return "".join("1" if q <= capacity and reachable[q] else "0" for q in queries)


def trail_answer(edges):
    """Construct a trail and check that its edges match the input multiset."""
    if not edges:
        return True
    graph = {}
    for edge_id, (a, b) in enumerate(edges):
        graph.setdefault(a, []).append((edge_id, b))
        graph.setdefault(b, []).append((edge_id, a))
    start = next((v for v, adjacent in graph.items() if len(adjacent) % 2), edges[0][0])
    stack, path, used = [start], [], set()
    while stack:
        adjacent = graph[stack[-1]]
        if not adjacent:
            path.append(stack.pop())
            continue
        edge_id, other = adjacent.pop()
        if edge_id not in used:
            used.add(edge_id)
            stack.append(other)
    original = Counter(tuple(sorted(e)) for e in edges)
    traversed = Counter(tuple(sorted(e)) for e in zip(path, path[1:]))
    return original == traversed


def subset_case(capacity, items, query_count, rng):
    # Even weights leave gaps below the exceptional odd weight.
    weights = [0, 2, 2, capacity + 1, capacity - 2]
    weights.extend(2 * rng.randrange(3, max(4, capacity // 8)) for _ in range(items - len(weights)))
    queries = [0, 1, 2, 4, 5, capacity - 2, capacity - 1, capacity, capacity + 1]
    queries.extend(rng.randrange(capacity + 2) for _ in range(query_count - len(queries)))
    text = f"bits {capacity} {len(weights)} {len(queries)}\n"
    text += " ".join(map(str, weights)) + "\n" + " ".join(map(str, queries)) + "\n"
    return text, subset_answer(capacity, weights, queries) + "\n"


def graph_case(vertices, rng):
    # Leave the final vertex isolated in each nonempty large graph.
    size = vertices - 1
    ring = [(i, (i + 1) % size) for i in range(size)]
    for _ in range(size):
        edge = (rng.randrange(size), rng.randrange(size))
        ring.extend((edge, edge))
    ring.append((0, 0))
    cut = size // 2
    apart = [(i, (i + 1) % cut) for i in range(cut)]
    apart += [(i, cut + (i + 1 - cut) % (size - cut)) for i in range(cut, size)]
    graphs = [[], [(0, 0), (0, 0)], ring.copy(), ring + [(0, 1)], apart,
              ring + [(0, 1), (2, 3)], [(0, 1), (0, 1), (2, 2)]]
    rows = [f"euler {len(graphs)}"]
    answers = []
    for edges in graphs:
        rng.shuffle(edges)
        rows.append(f"{vertices} {len(edges)}")
        rows.extend(f"{a} {b}" for a, b in edges)
        answers.append("YES" if trail_answer(edges) else "NO")
    return "\n".join(rows) + "\n", "\n".join(answers) + "\n"


def cases():
    params = (("short", 191, 64, 64, 64), ("medium", 4095, 225, 512, 768),
              ("long", 16383, 720, 1024, 4096))
    for i, (scale, capacity, items, queries, vertices) in enumerate(params):
        for problem, (text, answer) in (
                ("subset-sum", subset_case(capacity, items, queries, random.Random(2026120200 + 2*i))),
                ("euler-trail", graph_case(vertices, random.Random(2026120201 + 2*i)))):
            yield problem, scale, text.encode("ascii"), answer.encode("ascii")


def prepare():
    payloads = list(cases())
    programs = {lang: {"source": source, "source_sha256": sha256((HERE/source).read_bytes()).hexdigest()}
                for lang, source in SOURCES.items()}
    targets = []
    for problem, scale, data, answer in payloads:
        for lang in SOURCES:
            basename = f"{problem}-{scale}"
            targets.append(dict(case=f"{lang}-{basename}", problem=problem, scale=scale, language=lang,
                                input=f"{basename}.in", expected=f"{basename}.out",
                                input_sha256=sha256(data).hexdigest(), stdout_sha256=sha256(answer).hexdigest()))
    return dict(programs=programs, targets=targets), payloads


def registered():
    manifest, payloads = prepare()
    if manifest != json.loads((HERE/"registration.json").read_bytes()):
        raise ValueError("generated targets, answers or sources differ from registration")
    return manifest, payloads


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--export", type=Path, required=True, help="new directory for the self-contained panel")
    dest = cli.parse_args().export
    manifest, payloads = registered()
    dest.mkdir(parents=True)
    for problem, scale, data, answer in payloads:
        (dest/f"{problem}-{scale}.in").write_bytes(data)
        (dest/f"{problem}-{scale}.out").write_bytes(answer)
    for name in [*SOURCES.values(), "registration.json"]:
        shutil.copyfile(HERE/name, dest/name)
    print(f"Exported {len(manifest['targets'])} registered targets into {dest}")
