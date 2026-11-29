#include "common.hpp"
#include <cmath>

// A time block has at most block_size changing edges. Contract every stable edge first.
int main() {
    const auto p = read_problem();
    const int q = static_cast<int>(p.events.size());
    const int block_size = std::max(1, static_cast<int>(std::sqrt(q)));
    std::vector<char> active(p.edges.size());
    std::vector<int> marked(p.edges.size(), -1);
    for (int begin = 0; begin < q; begin += block_size) {
        const int end = std::min(q, begin + block_size);
        std::vector<int> changing;
        for (int t = begin; t < end; ++t) {
            int edge = p.events[t].edge;
            if (edge >= 0 && marked[edge] != begin) {
                marked[edge] = begin;
                changing.push_back(edge);
            }
        }
        RollbackDSU dsu(p.vertices);
        for (int edge = 0; edge < static_cast<int>(p.edges.size()); ++edge) {
            if (active[edge] && marked[edge] != begin) {
                auto [u, v] = p.edges[edge];
                dsu.unite(u, v);
            }
        }
        const auto checkpoint = dsu.checkpoint();
        for (int t = begin; t < end; ++t) {
            const auto& e = p.events[t];
            if (e.kind != '?') {
                active[e.edge] = e.kind == '+';
                continue;
            }
            for (int edge : changing) {
                if (active[edge]) {
                    auto [u, v] = p.edges[edge];
                    dsu.unite(u, v);
                }
            }
            answer(dsu.root(e.u) == dsu.root(e.v));
            dsu.restore(checkpoint);
        }
    }
}
