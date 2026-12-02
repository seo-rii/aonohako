import sys


def subset(stream):
    cap, n, q = next(stream), next(stream), next(stream)
    bits = 1
    mask = (1 << (cap + 1)) - 1
    for _ in range(n):
        weight = next(stream)
        if weight <= cap:
            bits = (bits | (bits << weight)) & mask
    return "".join("1" if x <= cap and (bits >> x) & 1 else "0" for x in (next(stream) for _ in range(q)))


def euler(stream):
    n, m = next(stream), next(stream)
    graph = [[] for _ in range(n)]
    for _ in range(m):
        a, b = next(stream), next(stream)
        graph[a].append(b)
        graph[b].append(a)
    active = [v for v in range(n) if graph[v]]
    if not active:
        return "YES"
    seen = {active[0]}
    stack = [active[0]]
    while stack:
        for v in graph[stack.pop()]:
            if v not in seen:
                seen.add(v)
                stack.append(v)
    odd = sum(len(graph[v]) % 2 for v in active)
    return "YES" if len(seen) == len(active) and odd in (0, 2) else "NO"


def main():
    mode, *tokens = sys.stdin.buffer.read().split()
    stream = map(int, tokens)
    if mode == b"bits":
        print(subset(stream))
    else:
        print("\n".join(euler(stream) for _ in range(next(stream))))


if __name__ == "__main__":
    main()
