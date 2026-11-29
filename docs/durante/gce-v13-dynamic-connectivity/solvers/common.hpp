#pragma once

#include <algorithm>
#include <iostream>
#include <map>
#include <utility>
#include <vector>

struct Event {
    char kind;
    int u, v, edge;
};

struct Problem {
    int vertices;
    std::vector<std::pair<int, int>> edges;
    std::vector<Event> events;
};

inline Problem read_problem() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    int n, q;
    std::cin >> n >> q;
    Problem p{n, {}, {}};
    std::map<std::pair<int, int>, int> ids;
    for (int i = 0; i < q; ++i) {
        char op;
        int u, v;
        std::cin >> op >> u >> v;
        --u;
        --v;
        int edge = -1;
        if (op != '?') {
            const auto pair = std::minmax(u, v);
            auto [it, inserted] = ids.try_emplace(pair, static_cast<int>(p.edges.size()));
            if (inserted) p.edges.emplace_back(pair);
            edge = it->second;
        }
        p.events.push_back({op, u, v, edge});
    }
    return p;
}

class RollbackDSU {
    struct Change {
        int child, parent, old_size;
    };
    std::vector<int> tree;
    std::vector<Change> changes;

public:
    explicit RollbackDSU(int n) : tree(n, -1) {}

    int root(int v) const {
        while (tree[v] >= 0) v = tree[v];
        return v;
    }

    void unite(int a, int b) {
        a = root(a);
        b = root(b);
        if (a == b) return;
        if (tree[a] > tree[b]) std::swap(a, b);
        changes.push_back({b, a, tree[b]});
        tree[a] += tree[b];
        tree[b] = a;
    }

    std::size_t checkpoint() const { return changes.size(); }

    void restore(std::size_t checkpoint) {
        while (changes.size() > checkpoint) {
            auto [child, parent, old_size] = changes.back();
            changes.pop_back();
            tree[parent] -= old_size;
            tree[child] = old_size;
        }
    }
};

inline void answer(bool connected) {
    std::cout << (connected ? "YES\n" : "NO\n");
}
