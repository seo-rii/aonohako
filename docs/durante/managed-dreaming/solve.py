"""Connect weighted trees to minimize the resulting vertex-to-vertex diameter."""
import sys


def minimum_diameter(graph, link):
    n = len(graph)
    visited = bytearray(n)
    parent = [-1] * n
    distance = [0] * n

    def sweep(start):
        far = start
        distance[start] = 0
        parent[start] = -1
        stack = [start]
        while stack:
            vertex = stack.pop()
            visited[vertex] = 1
            if distance[vertex] > distance[far]:
                far = vertex
            for child, weight in graph[vertex]:
                if child != parent[vertex]:
                    parent[child] = vertex
                    distance[child] = distance[vertex] + weight
                    stack.append(child)
        return far

    result = 0
    radii = []
    for root in range(n):
        if visited[root]:
            continue
        end = sweep(sweep(root))
        diameter = distance[end]
        result = max(result, diameter)
        radius = diameter
        while end != -1:
            radius = min(radius, max(distance[end], diameter - distance[end]))
            end = parent[end]
        radii.append(radius)
    radii.sort(reverse=True)
    if len(radii) >= 2:
        result = max(result, radii[0] + link + radii[1])
    if len(radii) >= 3:
        result = max(result, radii[1] + 2 * link + radii[2])
    return result


if __name__ == "__main__":
    numbers = iter(map(int, sys.stdin.buffer.read().split()))
    n, m, link = next(numbers), next(numbers), next(numbers)
    graph = [[] for _ in range(n)]
    for _ in range(m):
        u, v, weight = next(numbers), next(numbers), next(numbers)
        graph[u].append((v, weight))
        graph[v].append((u, weight))
    print(minimum_diameter(graph, link))
