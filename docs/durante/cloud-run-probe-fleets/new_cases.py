"""Deterministic fresh strings, graphs and managed-runtime inputs with independent answers."""
from heapq import heappop, heappush
from pathlib import Path
from random import Random
import sys

PREVIOUS = Path(__file__).resolve().parent.parent / "cloud-run-global-probes"
sys.path.append(str(PREVIOUS))
from holdout import fixture as managed_fixture

SCALES = ("short", "medium", "long")
MANAGED_SIZES = {"lis": (73, 10319, 143873), "components": (67, 5431, 45403), "dag": (83, 4861, 37781)}
NATIVE_SIZES = {"kmp": (230_003, 1_600_009, 6_500_011), "mst": (3527, 16229, 50021)}


def managed_inputs():
    for index, (problem, sizes) in enumerate(MANAGED_SIZES.items()):
        for level, (scale, count) in enumerate(zip(SCALES, sizes)):
            data, expected = managed_fixture(problem, count, 992317431 + index * 131 + level)
            yield problem, scale, data, expected


def pattern_case(length, pattern_length, seed):
    rng = Random(seed)
    # Random symbols break long prefixes. Inject periodic runs to guarantee
    # overlapping matches even for patterns much longer than a random run.
    translation = bytes(b"abca"[i % 4] for i in range(256))
    text = bytearray(rng.randbytes(length).translate(translation))
    pattern = (b"ab" * pattern_length)[:pattern_length]
    run = (b"ab" * (pattern_length + 5))[:pattern_length + 10]
    for place in range(19, length - len(run), 389):
        text[place:place + len(run)] = run
    answer, start = 0, 0
    while True:
        idx = text.find(pattern, start)
        if idx < 0:
            break
        answer += 1
        start = idx + 1
    return b"kmp\n" + pattern + b"\n" + text + b"\n", f"{answer}\n"


def tree_case(vertices, seed):
    rng = Random(seed)
    labels = list(range(vertices))
    rng.shuffle(labels)
    edges = [(u, v, rng.randrange(1, 1_000_001)) for u, v in zip(labels, labels[1:])]
    for i in range(4 * vertices):
        u = rng.randrange(vertices)
        v = u if i % 31 == 0 else rng.randrange(vertices)
        weight = (i % 11) if i % 7 == 0 else rng.randrange(1, 1_000_001)
        edges.append((u, v, weight))
    rng.shuffle(edges)
    # Prim's algorithm is independent of the submissions' Kruskal traversal.
    adjacency = [[] for _ in range(vertices)]
    for u, v, weight in edges:
        adjacency[u].append((weight, v))
        adjacency[v].append((weight, u))
    seen = bytearray(vertices)
    connected, total = 0, 0
    pending = [(0, 0)]
    while connected < vertices:
        weight, u = heappop(pending)
        if seen[u]:
            continue
        seen[u] = 1
        connected += 1
        total += weight
        for item in adjacency[u]:
            if not seen[item[1]]:
                heappush(pending, item)
    header = f"mst\n{vertices} {len(edges)}\n"
    data = header + "".join(f"{u} {v} {weight}\n" for u, v, weight in edges)
    return data.encode(), f"{total}\n"


def native_inputs():
    for i, (scale, size) in enumerate(zip(SCALES, NATIVE_SIZES["kmp"])):
        data, expected = pattern_case(size, (13, 29, 53)[i], 514334511 + i)
        yield "kmp", scale, data, expected
    for i, (scale, size) in enumerate(zip(SCALES, NATIVE_SIZES["mst"])):
        data, expected = tree_case(size, 335722911 + i)
        yield "mst", scale, data, expected
