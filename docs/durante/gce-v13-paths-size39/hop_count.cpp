#include "../gce-v13-paths-holdouts/graph.hpp"

#include <queue>

// This submission counts the number of edges and ignores each edge's weight.
void solve(const Graph& graph, Distances& distance) {
    std::queue<int> pending;
    pending.push(0);
    while (!pending.empty()) {
        int u = pending.front();
        pending.pop();
        for (const Edge& edge : graph[u]) {
            if (distance[edge.to] == std::numeric_limits<Distance>::max()) {
                distance[edge.to] = distance[u] + 1;
                pending.push(edge.to);
            }
        }
    }
}

int main() {
    return run_shortest_paths(solve);
}
