#pragma once

#include "../gce-qualified-judge/corpus/generator.hpp"
#include <cstdint>
#include <iostream>
#include <limits>
#include <numeric>
#include <vector>

struct Edge {
    int to;
    int weight;
};
using Graph = std::vector<std::vector<Edge>>;
using Distance = std::uint64_t;
using Distances = std::vector<Distance>;

inline int run_shortest_paths(void (*solve)(const Graph&, Distances&)) {
    int n, extra_edges, max_weight;
    std::uint32_t seed;
    if (!(std::cin >> n >> extra_edges >> max_weight >> seed) ||
        n < 2 || extra_edges < 0 || max_weight < 1) {
        return 1;
    }
    Generator random(seed);
    Graph graph(n);
    for (int u = 0; u < n; ++u) {
        int weight = 1 + random.next() % max_weight;
        graph[u].push_back({(u + 1) % n, weight});
    }
    for (int i = 0; i < extra_edges; ++i) {
        int u = random.next() % n;
        int v = (u + 1 + random.next() % (n - 1)) % n;
        int weight = 1 + random.next() % max_weight;
        graph[u].push_back({v, weight});
    }

    Distances distance(n, std::numeric_limits<Distance>::max());
    distance[0] = 0;
    solve(graph, distance);
    std::cout << std::accumulate(distance.begin(), distance.end(), Distance{0}) << '\n';
    return 0;
}
