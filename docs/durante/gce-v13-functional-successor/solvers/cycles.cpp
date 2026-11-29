#include "common.hpp"

#include <cstdint>
#include <iostream>
#include <utility>
#include <vector>

int main() {
    auto data = read_input();
    const int n = static_cast<int>(data.next.size());
    std::vector<int> indegree(n), first_predecessor(n, -1), next_predecessor(n);
    for (int vertex = 0; vertex < n; ++vertex) {
        const int target = data.next[vertex];
        ++indegree[target];
        next_predecessor[vertex] = first_predecessor[target];
        first_predecessor[target] = vertex;
    }

    // After peeling the in-trees, exactly the cycle vertices have positive indegree.
    std::vector<int> leaves;
    for (int vertex = 0; vertex < n; ++vertex) {
        if (indegree[vertex] == 0) {
            leaves.push_back(vertex);
        }
    }
    for (std::size_t i = 0; i < leaves.size(); ++i) {
        const int target = data.next[leaves[i]];
        if (--indegree[target] == 0) {
            leaves.push_back(target);
        }
    }

    std::vector<std::vector<std::size_t>> queries_at(n);
    for (std::size_t i = 0; i < data.queries.size(); ++i) {
        queries_at[data.queries[i].start].push_back(i);
    }
    std::vector<int> answers(data.queries.size()), path(n), cycle;
    std::vector<bool> seen_cycle(n);
    std::vector<std::pair<int, int>> stack;
    for (int start = 0; start < n; ++start) {
        if (indegree[start] == 0 || seen_cycle[start]) {
            continue;
        }
        cycle.clear();
        for (int vertex = start; !seen_cycle[vertex]; vertex = data.next[vertex]) {
            seen_cycle[vertex] = true;
            cycle.push_back(vertex);
        }

        for (std::size_t entry = 0; entry < cycle.size(); ++entry) {
            stack.emplace_back(cycle[entry], 0);
            while (!stack.empty()) {
                const auto [vertex, depth] = stack.back();
                stack.pop_back();
                // Preorder leaves the ancestors of this vertex in path[0..depth).
                path[depth] = vertex;
                for (const auto i : queries_at[vertex]) {
                    const auto steps = data.queries[i].steps;
                    if (steps < static_cast<std::uint64_t>(depth)) {
                        answers[i] = path[depth - static_cast<int>(steps)];
                    } else {
                        const auto offset = (steps - depth) % cycle.size();
                        answers[i] = cycle[(entry + offset) % cycle.size()];
                    }
                }
                for (int child = first_predecessor[vertex]; child != -1;
                     child = next_predecessor[child]) {
                    if (indegree[child] == 0) {
                        stack.emplace_back(child, depth + 1);
                    }
                }
            }
        }
    }
    for (int answer : answers) {
        std::cout << answer + 1 << '\n';
    }
}
