"""Generate deterministic input files and gold answers for the shared managed-runtime panel."""
import argparse
from bisect import bisect_right
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from random import Random

MOD = 1_000_000_007
SIZES = {
    "rank": (23, 5_000, 80_000),
    "pairs": (27, 10_000, 125_000),
    "bfs": (22, 2_000, 20_000),
    "intervals": (30, 4_000, 50_000),
    "walk": (29, 20_000, 180_000),
}
SCALES = ("short", "medium", "long")


def generate(problem, n, seed):
    rng = Random(seed)
    if problem == "rank":
        # A narrow component creates many ties even in long inputs.
        values = [rng.randrange(64 if i % 3 else 1_000_000) for i in range(n)]
        counts = Counter(values)
        position = 0
        answer = 0
        for value, count in sorted(counts.items()):
            answer += value * count * (2 * position + count + 1) // 2
            position += count
        rows = [str(n), " ".join(map(str, values))]
        answer %= MOD
    elif problem == "pairs":
        values = [rng.randrange(max(3, n // 8)) for _ in range(n)]
        # Equal adjacent runs after sorting provide an oracle without a hash counter.
        values_sorted = sorted(values)
        start = answer = 0
        for i in range(1, n + 1):
            if i == n or values_sorted[i] != values_sorted[start]:
                length = i - start
                answer += length * (length - 1) // 2
                start = i
        rows = [str(n), " ".join(map(str, values))]
    elif problem == "bfs":
        split = 3 * n // 4
        edges = [(i, i + 1) for i in range(split - 1)]
        for i in range(3 * n):
            lo, hi = (split, n) if i % 5 == 0 else (0, split)
            edges.append((rng.randrange(lo, hi), rng.randrange(lo, hi)))
        rng.shuffle(edges)
        adjacency = [[] for _ in range(n)]
        for src, dst in edges:
            adjacency[src].append(dst)
        # Traverse one distance layer at a time. Unreachable vertices contribute zero.
        visited = {0}
        wave = {0}
        level = answer = 0
        while wave:
            answer += (level + 1) * sum(vertex + 1 for vertex in wave)
            wave = {dst for src in wave for dst in adjacency[src]} - visited
            visited.update(wave)
            level += 1
        answer %= MOD
        rows = [f"{n} {len(edges)}", *(f"{u} {v}" for u, v in edges)]
    elif problem == "intervals":
        horizon = max(8, n // 2)
        jobs = []
        for _ in range(n):
            start = rng.randrange(horizon)
            end = min(horizon, start + rng.randrange(1, 25))
            jobs.append((start, end, rng.randrange(1, 1001)))
        # The oracle sorts by finish time and binary-searches the preceding compatible job.
        finished = sorted(jobs, key=lambda j: j[1])
        ends = [end for _, end, _ in finished]
        best = [0]
        for i, (start, _, value) in enumerate(finished):
            prev = bisect_right(ends, start, 0, i)
            best.append(max(best[-1], best[prev] + value))
        answer = best[-1]
        rows = [f"{n} {horizon}", *(f"{s} {e} {v}" for s, e, v in jobs)]
    elif problem == "walk":
        # At square i the mask selects the permitted jumps of lengths 1, 2 and 3.
        # Keeping jump 1 available ensures the long computation does not die out.
        masks = [1 | rng.randrange(4) << 1 for _ in range(n)]
        ways = [0] * (n + 3)
        ways[n] = 1
        for i in reversed(range(n)):
            ways[i] = sum(ways[i + k] for k in (1, 2, 3) if masks[i] & (1 << (k - 1))) % MOD
        answer = ways[0]
        rows = [str(n), " ".join(map(str, masks))]
    else:
        raise ValueError(problem)
    return (problem + "\n" + "\n".join(rows) + "\n").encode(), f"{answer}\n"


def generate_panel(directory):
    directory.mkdir(parents=True, exist_ok=True)
    manifest = []
    for index, (problem, sizes) in enumerate(SIZES.items()):
        for scale_index, (scale, size) in enumerate(zip(SCALES, sizes)):
            data, output = generate(problem, size, 314159 + 100 * index + scale_index)
            name = f"{problem}-{scale}"
            path = directory / f"{name}.in"
            path.write_bytes(data)
            manifest.append(dict(id=name, input=path.name, expected=output,
                                 input_sha256=sha256(data).hexdigest(), problem=problem, scale=scale))
    (directory / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output_dir", type=Path)
    generate_panel(parser.parse_args().output_dir)
