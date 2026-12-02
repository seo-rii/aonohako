"""Generate original IOI Dreaming fixtures and validate answers by rerooting."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from random import Random

HERE = Path(__file__).resolve().parent
PROGRAMS = {"jvm": "Main.java", "beam": "dreaming.erl", "pypy": "solve.py", "js": "solve.js"}
# Sizes and generators are fixed inputs for all runtimes.
SHAPES = {"single": ([1], 9), "mixed": ([1, 11, 18, 7, 19, 6, 3], 403),
          "shuffled": ([1501, 2009, 1999, 7, 17, 2000, 467], 7919),
          "long-path": ([100_000], 37),
          "many-trees": ([23, 311, 19, 2, 1301, 197, 1, 33] * 52, 9991)}


def forest(name):
    sizes, link = SHAPES[name]
    n = sum(sizes)
    rng = Random(int.from_bytes(sha256(name.encode()).digest(), "big"))
    ids = list(range(n))
    rng.shuffle(ids)
    edges = []
    base = 0
    for tree, size in enumerate(sizes):
        for i in range(1, size):
            if name == "long-path" or tree % 4 == 0:
                parent = i - 1
            elif tree % 4 == 1:
                parent = 0
            elif tree % 4 == 2:
                parent = (i - 1) // 2
            else:
                parent = rng.randrange(i)
            a, b = ids[base + parent], ids[base + i]
            edges.append((a, b, rng.randrange(1, 10_001)))
        base += size
    rng.shuffle(edges)
    return n, edges, link


def oracle(n, edges, link):
    graph = [[] for _ in range(n)]
    for a, b, weight in edges:
        graph[a].append((b, weight))
        graph[b].append((a, weight))
    parent = [-2] * n
    first, second, deepest = [0] * n, [0] * n, [-1] * n
    above = [0] * n
    centers = []
    for root in range(n):
        if parent[root] != -2:
            continue
        order = [root]
        parent[root] = -1
        for u in order:
            for v, _ in graph[u]:
                if v != parent[u]:
                    parent[v] = u
                    order.append(v)
        for u in reversed(order):
            for v, weight in graph[u]:
                if v == parent[u]:
                    continue
                candidate = first[v] + weight
                if candidate >= first[u]:
                    first[u], second[u], deepest[u] = candidate, first[u], v
                elif candidate > second[u]:
                    second[u] = candidate
        for u in order:
            for v, weight in graph[u]:
                if v != parent[u]:
                    sibling = second[u] if v == deepest[u] else first[u]
                    above[v] = max(above[u], sibling) + weight
        center = min(order, key=lambda u: max(above[u], first[u]))
        centers.append((max(above[center], first[center]), center))
    # Construct an optimal tree explicitly, then measure its actual diameter.
    _, hub = max(centers)
    for _, center in centers:
        if center != hub:
            graph[hub].append((center, link))
            graph[center].append((hub, link))

    def farthest(start):
        best = (0, start)
        stack = [(start, -1, 0)]
        while stack:
            u, prev, dist = stack.pop()
            best = max(best, (dist, u))
            for v, weight in graph[u]:
                if v != prev:
                    stack.append((v, u, dist + weight))
        return best

    return farthest(farthest(hub)[1])[0]


def payloads():
    for name in SHAPES:
        n, edges, link = forest(name)
        raw = (f"{n} {len(edges)} {link}\n" + "".join(f"{u} {v} {w}\n" for u, v, w in edges)).encode()
        answer = f"{oracle(n, edges, link)}\n".encode()
        yield name, raw, answer


def manifest(cases):
    targets = []
    for language, filename in PROGRAMS.items():
        program = sha256((HERE / filename).read_bytes()).hexdigest()
        for name, raw, answer in cases:
            targets.append(dict(case=f"{language}-dreaming-{name}", language=language, input=name + ".in",
                                expected=name + ".out", input_sha256=sha256(raw).hexdigest(),
                                stdout_sha256=sha256(answer).hexdigest(), program=filename, program_sha256=program))
    return dict(problem="IOI 2013 Dreaming", targets=targets)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export", type=Path)
    args = parser.parse_args()
    cases = list(payloads())
    result = json.dumps(manifest(cases), sort_keys=True, indent=2) + "\n"
    if args.export:
        if result != (HERE / "registration.json").read_text():
            raise ValueError("different registered target, answer or source")
        args.export.mkdir()
        for name, raw, answer in cases:
            (args.export / (name + ".in")).write_bytes(raw)
            (args.export / (name + ".out")).write_bytes(answer)
        for filename in PROGRAMS.values():
            (args.export / filename).write_bytes((HERE / filename).read_bytes())
        (args.export / "registration.json").write_text(result)
    else:
        print(result, end="")
