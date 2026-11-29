#include "../../gce-v13-dynamic-connectivity/solvers/common.hpp"
#include <set>

int main() {
    const auto p = read_problem();
    std::vector<std::set<int>> adj(p.vertices);
    std::vector<int> component(p.vertices);
    std::vector<int> stack;
    for (const auto& e : p.events) {
        if (e.kind == '+') {
            adj[e.u].insert(e.v);
            adj[e.v].insert(e.u);
        } else if (e.kind == '-') {
            adj[e.u].erase(e.v);
            adj[e.v].erase(e.u);
        } else {
            // Recompute the connected components of the current snapshot by DFS.
            std::fill(component.begin(), component.end(), -1);
            for (int start = 0; start < p.vertices; ++start) {
                if (component[start] != -1) continue;
                stack.push_back(start);
                component[start] = start;
                while (!stack.empty()) {
                    int vertex = stack.back();
                    stack.pop_back();
                    for (int next : adj[vertex]) {
                        if (component[next] == -1) {
                            component[next] = start;
                            stack.push_back(next);
                        }
                    }
                }
            }
            answer(component[e.u] == component[e.v]);
        }
    }
}
