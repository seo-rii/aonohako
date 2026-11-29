#include "common.hpp"

static int root(std::vector<int>& parent, int v) {
    while (parent[v] >= 0) {
        int next = parent[v];
        if (parent[next] >= 0) parent[v] = parent[next];
        v = next;
    }
    return v;
}

int main() {
    const auto p = read_problem();
    std::vector<char> active(p.edges.size());
    std::vector<int> parent(p.vertices);
    for (const auto& e : p.events) {
        if (e.kind != '?') {
            active[e.edge] = e.kind == '+';
            continue;
        }
        std::fill(parent.begin(), parent.end(), -1);
        for (int edge = 0; edge < static_cast<int>(p.edges.size()); ++edge) {
            if (!active[edge]) continue;
            auto [u, v] = p.edges[edge];
            int a = root(parent, u), b = root(parent, v);
            if (a == b) continue;
            if (parent[a] > parent[b]) std::swap(a, b);
            parent[a] += parent[b];
            parent[b] = a;
        }
        answer(root(parent, e.u) == root(parent, e.v));
    }
}
