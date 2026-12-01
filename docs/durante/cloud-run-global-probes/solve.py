from bisect import bisect_left
import sys


def solve(name, n, nums):
    if name == b"lis":
        tails = []
        for x in nums:
            i = bisect_left(tails, x)
            if i == len(tails):
                tails.append(x)
            else:
                tails[i] = x
        return len(tails)
    m = next(nums)
    if name == b"components":
        parent = list(range(n))
        size = [1] * n

        def root(x):
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        pairs = 0
        for _ in range(m):
            a, b = root(next(nums)), root(next(nums))
            if a == b:
                continue
            if size[a] < size[b]:
                a, b = b, a
            pairs += size[a] * size[b]
            parent[b] = a
            size[a] += size[b]
        return pairs
    if name == b"dag":
        dist = [None] * n
        dist[0] = 0
        for _ in range(m):
            u, v, w = next(nums), next(nums), next(nums)
            if dist[u] is not None:
                cost = dist[u] + w
                if dist[v] is None or cost < dist[v]:
                    dist[v] = cost
        return sum((v + 1) * cost for v, cost in enumerate(dist) if cost is not None)
    raise ValueError(name)


if __name__ == "__main__":
    tokens = iter(sys.stdin.buffer.read().split())
    print(solve(next(tokens), int(next(tokens)), map(int, tokens)))
