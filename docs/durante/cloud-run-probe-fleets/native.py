"""Solve the two registered ordinary contest problems from standard input."""
import sys


def pattern_matches(pattern, text):
    prefix = [0] * len(pattern)
    matched = 0
    for pos in range(1, len(pattern)):
        while matched and pattern[pos] != pattern[matched]:
            matched = prefix[matched - 1]
        if pattern[pos] == pattern[matched]:
            matched += 1
        prefix[pos] = matched
    answer = matched = 0
    for symbol in text:
        while matched and symbol != pattern[matched]:
            matched = prefix[matched - 1]
        if symbol == pattern[matched]:
            matched += 1
        if matched == len(pattern):
            answer += 1
            matched = prefix[matched - 1]
    return answer


def spanning_tree(vertices, edges):
    parent = list(range(vertices))
    sizes = [1] * vertices

    def find(u):
        while u != parent[u]:
            parent[u] = parent[parent[u]]
            u = parent[u]
        return u

    selected = total = 0
    for weight, u, v in sorted(edges):
        a, b = find(u), find(v)
        if a == b:
            continue
        if sizes[a] < sizes[b]:
            a, b = b, a
        parent[b] = a
        sizes[a] += sizes[b]
        total += weight
        selected += 1
        if selected == vertices - 1:
            break
    return total


def main():
    source = sys.stdin.buffer
    problem = source.readline().strip()
    if problem == b"kmp":
        return pattern_matches(source.readline().strip(), source.readline().strip())
    if problem == b"mst":
        n, count = map(int, source.readline().split())
        edges = []
        for _ in range(count):
            u, v, weight = map(int, source.readline().split())
            edges.append((weight, u, v))
        return spanning_tree(n, edges)
    raise ValueError("unknown problem")


if __name__ == "__main__":
    print(main())
