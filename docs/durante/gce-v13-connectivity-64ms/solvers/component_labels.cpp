#include "../../gce-v13-dynamic-connectivity/solvers/common.hpp"

// Keep component labels across operations. A deletion may split one component
// into two; a search from an endpoint either finds the other or enumerates one side.
class Components {
    const Problem& p;
    std::vector<std::vector<std::pair<int, int>>> adj;
    std::vector<char> active;
    std::vector<std::vector<int>> members;
    std::vector<int> label, position, free_labels, queue, seen;

    void merge(int a, int b) {
        if (a == b) return;
        if (members[a].size() < members[b].size()) std::swap(a, b);
        for (int v : members[b]) {
            label[v] = a;
            position[v] = static_cast<int>(members[a].size());
            members[a].push_back(v);
        }
        members[b].clear();
        free_labels.push_back(b);
    }

    void check_split(int u, int v, int time) {
        if (u == v) return;
        queue.clear();
        queue.push_back(u);
        seen[u] = time;
        for (std::size_t i = 0; i < queue.size(); ++i) {
            for (auto [next, edge] : adj[queue[i]]) {
                if (!active[edge] || seen[next] == time) continue;
                if (next == v) return;
                seen[next] = time;
                queue.push_back(next);
            }
        }
        int a = label[u], b = free_labels.back();
        free_labels.pop_back();
        for (int x : queue) {
            const int slot = position[x], last = members[a].back();
            members[a][slot] = last;
            position[last] = slot;
            members[a].pop_back();
            position[x] = static_cast<int>(members[b].size());
            members[b].push_back(x);
            label[x] = b;
        }
    }

public:
    explicit Components(const Problem& problem)
        : p(problem), adj(p.vertices), active(p.edges.size()), members(p.vertices),
          label(p.vertices), position(p.vertices), seen(p.vertices, -1) {
        for (int v = 0; v < p.vertices; ++v) {
            members[v].push_back(v);
            label[v] = v;
        }
        for (int i = 0; i < static_cast<int>(p.edges.size()); ++i) {
            auto [u, v] = p.edges[i];
            adj[u].push_back({v, i});
            adj[v].push_back({u, i});
        }
    }

    void solve() {
        for (int i = 0; i < static_cast<int>(p.events.size()); ++i) {
            const auto& e = p.events[i];
            if (e.kind == '+') {
                active[e.edge] = true;
                merge(label[e.u], label[e.v]);
            } else if (e.kind == '-') {
                active[e.edge] = false;
                check_split(e.u, e.v, i);
            } else {
                answer(label[e.u] == label[e.v]);
            }
        }
    }
};

int main() {
    const auto p = read_problem();
    Components(p).solve();
}
