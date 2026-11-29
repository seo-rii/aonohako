#include "common.hpp"

int main() {
    const auto p = read_problem();
    std::vector<std::vector<std::pair<int, int>>> adj(p.vertices);
    for (int i = 0; i < static_cast<int>(p.edges.size()); ++i) {
        auto [u, v] = p.edges[i];
        adj[u].push_back({v, i});
        adj[v].push_back({u, i});
    }
    std::vector<char> active(p.edges.size());
    std::vector<int> seen(p.vertices, -1), queue(p.vertices);
    for (int t = 0; t < static_cast<int>(p.events.size()); ++t) {
        const auto& e = p.events[t];
        if (e.kind != '?') {
            active[e.edge] = e.kind == '+';
            continue;
        }
        int tail = 1;
        queue[0] = e.u;
        seen[e.u] = t;
        for (int head = 0; head < tail && seen[e.v] != t; ++head) {
            for (auto [v, edge] : adj[queue[head]]) {
                if (active[edge] && seen[v] != t) {
                    seen[v] = t;
                    queue[tail++] = v;
                }
            }
        }
        answer(seen[e.v] == t);
    }
}
