"""New contest problems with independent answer algorithms for the blinded target set."""
import heapq
from random import Random


SIZES = {"lis": (39, 7800, 118000), "components": (45, 4100, 35000), "dag": (47, 3800, 30000)}
SCALES = ("short", "medium", "long")


def fixture(problem, count, seed):
    rng = Random(seed)
    if problem == "lis":
        # Fenwick maximum over compressed value coordinates. The solvers instead
        # maintain the smallest known tail for each subsequence length.
        values = [rng.randrange(2048 if i % 3 else 1_000_000) for i in range(count)]
        rank = {v: i for i, v in enumerate(sorted(set(values)), 1)}
        tree = [0] * (len(rank) + 1)
        best = 0
        for v in values:
            idx = rank[v]
            i, prefix = idx - 1, 0
            while i:
                prefix = max(prefix, tree[i])
                i &= i - 1
            score = prefix + 1
            best = max(score, best)
            while idx < len(tree):
                tree[idx] = max(tree[idx], score)
                idx += idx & -idx
        lines = [str(count), " ".join(map(str, values))]
    elif problem == "components":
        # Repeated unions, self edges and isolated vertices. Count unordered
        # connected pairs using a graph traversal instead of union-find.
        edges = []
        adj = [[] for _ in range(count)]
        for i in range(2 * count):
            u = rng.randrange(count - 2)
            v = u if i % 19 == 0 else (u + rng.randrange(1, 30)) % (count - 2)
            edges.append((u, v))
            adj[u].append(v)
            adj[v].append(u)
        best, seen = 0, set()
        for start in range(count):
            if start in seen:
                continue
            seen.add(start)
            stack, size = [start], 0
            while stack:
                vertex = stack.pop()
                size += 1
                for neighbor in adj[vertex]:
                    if neighbor not in seen:
                        seen.add(neighbor)
                        stack.append(neighbor)
            best += size * (size - 1) // 2
        lines = [f"{count} {len(edges)}", *(f"{u} {v}" for u, v in edges)]
    elif problem == "dag":
        # Edges arrive in topological order. All submissions relax them in one
        # pass. Dijkstra independently computes distances for the gold output.
        adj = [[] for _ in range(count)]
        edges = []
        for u in range(count - 2):
            for v in (u + 1, rng.randrange(u + 1, count - 1), rng.randrange(u + 1, count - 1)):
                weight = rng.randrange(1, 997)
                edges.append((u, v, weight))
                adj[u].append((v, weight))
        distances = {0: 0}
        heap = [(0, 0)]
        while heap:
            d, u = heapq.heappop(heap)
            if d != distances[u]:
                continue
            for v, weight in adj[u]:
                cand = d + weight
                if v not in distances or cand < distances[v]:
                    distances[v] = cand
                    heapq.heappush(heap, (cand, v))
        best = sum((v+1)*d for v, d in distances.items())
        lines = [f"{count} {len(edges)}", *(f"{u} {v} {w}" for u, v, w in edges)]
    else:
        raise ValueError(problem)
    return (problem + "\n" + "\n".join(lines) + "\n").encode(), f"{best}\n"


def inputs():
    for index, (problem, sizes) in enumerate(SIZES.items()):
        for j, (scale, n) in enumerate(zip(SCALES, sizes)):
            data, answer = fixture(problem, n, 77189741 + 191 * index + j)
            yield problem, scale, data, answer
