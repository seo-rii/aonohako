#include <algorithm>
#include <cstdint>
#include <iostream>
#include <numeric>
#include <string>
#include <tuple>
#include <vector>

std::int64_t matches(const std::string& pattern, const std::string& text) {
    std::vector<std::size_t> prefix(pattern.size());
    for (std::size_t i = 1, matched = 0; i < pattern.size(); ++i) {
        while (matched && pattern[matched] != pattern[i])
            matched = prefix[matched - 1];
        if (pattern[matched] == pattern[i])
            ++matched;
        prefix[i] = matched;
    }

    std::size_t matched = 0;
    std::int64_t answer = 0;
    for (char c : text) {
        while (matched && pattern[matched] != c)
            matched = prefix[matched - 1];
        if (pattern[matched] == c)
            ++matched;
        if (matched == pattern.size()) {
            ++answer;
            matched = prefix[matched - 1];
        }
    }
    return answer;
}

class Components {
public:
    explicit Components(int n) : parent(n), size(n, 1) {
        std::iota(parent.begin(), parent.end(), 0);
    }

    bool merge(int u, int v) {
        u = root(u);
        v = root(v);
        if (u == v)
            return false;
        if (size[u] < size[v])
            std::swap(u, v);
        parent[v] = u;
        size[u] += size[v];
        return true;
    }

private:
    std::vector<int> parent;
    std::vector<int> size;

    int root(int vertex) {
        while (vertex != parent[vertex]) {
            parent[vertex] = parent[parent[vertex]];
            vertex = parent[vertex];
        }
        return vertex;
    }
};

std::int64_t spanning_tree() {
    int vertices, edge_count;
    std::cin >> vertices >> edge_count;
    std::vector<std::tuple<int, int, int>> edges;
    edges.reserve(edge_count);
    for (int i = 0; i < edge_count; ++i) {
        int u, v, weight;
        std::cin >> u >> v >> weight;
        edges.emplace_back(weight, u, v);
    }
    std::sort(edges.begin(), edges.end());
    Components components(vertices);
    int selected = 0;
    std::int64_t total = 0;
    for (auto [weight, u, v] : edges) {
        if (components.merge(u, v)) {
            total += weight;
            if (++selected == vertices - 1)
                break;
        }
    }
    return total;
}

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    std::string problem;
    std::cin >> problem;
    if (problem == "kmp") {
        std::string pattern, text;
        std::cin >> pattern >> text;
        if (pattern.empty())
            return 1;
        std::cout << matches(pattern, text) << '\n';
    } else if (problem == "mst") {
        std::cout << spanning_tree() << '\n';
    } else {
        return 1;
    }
}
