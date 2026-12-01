"""Reference submission for PyPy. Read one case, print its integer answer."""
from collections import deque
import sys

MOD = 1_000_000_007


def solve(problem, numbers):
    data = iter(numbers)
    n = next(data)
    if problem == b"rank":
        return sum(i * x for i, x in enumerate(sorted(data), 1)) % MOD
    if problem == b"pairs":
        counts = {}
        pairs = 0
        for value in data:
            count = counts.get(value, 0)
            pairs += count
            counts[value] = count + 1
        return pairs
    if problem == b"bfs":
        edges = next(data)
        neighbors = [[] for _ in range(n)]
        for _ in range(edges):
            src, dst = next(data), next(data)
            neighbors[src].append(dst)
        distances = [-1] * n
        distances[0] = 0
        queue = deque([0])
        while queue:
            src = queue.popleft()
            for dst in neighbors[src]:
                if distances[dst] == -1:
                    distances[dst] = distances[src] + 1
                    queue.append(dst)
        return sum((i + 1) * (d + 1) for i, d in enumerate(distances)) % MOD
    if problem == b"intervals":
        horizon = next(data)
        jobs = [[] for _ in range(horizon)]
        for _ in range(n):
            start, end, value = next(data), next(data), next(data)
            jobs[start].append((end, value))
        best = [0] * (horizon + 1)
        for t in range(horizon - 1, -1, -1):
            score = best[t + 1]
            for end, value in jobs[t]:
                score = max(score, best[end] + value)
            best[t] = score
        return best[0]
    if problem == b"walk":
        curr, following, last = 1, 0, 0
        for mask in data:
            curr, following, last = ((following + (curr if mask & 1 else 0)) % MOD,
                                     (last + (curr if mask & 2 else 0)) % MOD,
                                     curr if mask & 4 else 0)
        return curr
    raise ValueError(problem)


if __name__ == "__main__":
    name, *tokens = sys.stdin.buffer.read().split()
    print(solve(name, map(int, tokens)))
