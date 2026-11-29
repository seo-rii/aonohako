#include "common.hpp"

// At each segment of time, unite the edges that are alive throughout it.
class Timeline {
    const Problem& p;
    std::vector<std::vector<int>> intervals;
    RollbackDSU dsu;

    void insert(int node, int lo, int hi, int begin, int end, int edge) {
        if (end <= lo || hi <= begin) return;
        if (begin <= lo && hi <= end) {
            intervals[node].push_back(edge);
            return;
        }
        int mid = lo + (hi - lo) / 2;
        insert(2 * node, lo, mid, begin, end, edge);
        insert(2 * node + 1, mid, hi, begin, end, edge);
    }

    void visit(int node, int lo, int hi) {
        auto checkpoint = dsu.checkpoint();
        for (int edge : intervals[node]) {
            auto [u, v] = p.edges[edge];
            dsu.unite(u, v);
        }
        if (hi - lo == 1) {
            const auto& event = p.events[lo];
            if (event.kind == '?') answer(dsu.root(event.u) == dsu.root(event.v));
        } else {
            int mid = lo + (hi - lo) / 2;
            visit(2 * node, lo, mid);
            visit(2 * node + 1, mid, hi);
        }
        dsu.restore(checkpoint);
    }

public:
    explicit Timeline(const Problem& problem)
        : p(problem), intervals(4 * p.events.size()), dsu(p.vertices) {}

    void solve() {
        const int q = static_cast<int>(p.events.size());
        if (q == 0) return;
        std::vector<int> begin(p.edges.size(), -1);
        for (int t = 0; t < q; ++t) {
            const auto& event = p.events[t];
            if (event.kind == '+') begin[event.edge] = t;
            if (event.kind == '-') {
                insert(1, 0, q, begin[event.edge], t, event.edge);
                begin[event.edge] = -1;
            }
        }
        for (int edge = 0; edge < static_cast<int>(p.edges.size()); ++edge) {
            if (begin[edge] >= 0) insert(1, 0, q, begin[edge], q, edge);
        }
        visit(1, 0, q);
    }
};

int main() {
    const auto p = read_problem();
    Timeline(p).solve();
}
