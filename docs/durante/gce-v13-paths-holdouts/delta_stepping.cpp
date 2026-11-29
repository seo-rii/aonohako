// Sequential delta-stepping with sparse distance buckets of width 16.
#include "graph.hpp"
#include <map>
#include <utility>

void solve(const Graph& graph, Distances& distance) {
    constexpr int delta = 16;
    using Entry = std::pair<int, Distance>;
    std::map<Distance, std::vector<Entry>> buckets;
    buckets[0].emplace_back(0, 0);
    std::vector<bool> settled(graph.size());
    std::vector<int> group;

    auto relax = [&](int v, Distance candidate) {
        if (candidate < distance[v]) {
            distance[v] = candidate;
            buckets[candidate / delta].emplace_back(v, candidate);
        }
    };
    while (!buckets.empty()) {
        auto current = buckets.begin();
        auto& entries = current->second;
        group.clear();
        // Light edges can improve a vertex again within the current bucket.
        while (!entries.empty()) {
            auto [u, d] = entries.back();
            entries.pop_back();
            if (d != distance[u]) continue;
            if (!settled[u]) {
                settled[u] = true;
                group.push_back(u);
            }
            for (auto [v, weight] : graph[u]) {
                if (weight <= delta) relax(v, d + weight);
            }
        }
        buckets.erase(current);
        // Each vertex in this bucket now has its final distance. Heavy edges
        // reach only higher buckets, so each needs a single relaxation.
        for (int u : group) {
            for (auto [v, weight] : graph[u]) {
                if (weight > delta) relax(v, distance[u] + weight);
            }
        }
    }
}

int main() {
    return run_shortest_paths(solve);
}
