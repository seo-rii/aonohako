// Dijkstra with one heap position per unsettled vertex and four children per node.
#include "graph.hpp"
#include <algorithm>
#include <cstddef>

class IndexedHeap {
    static constexpr std::size_t arity = 4;
    static constexpr std::size_t absent = std::numeric_limits<std::size_t>::max();
    const Distances& distance;
    std::vector<int> heap;
    std::vector<std::size_t> position;

    void place(std::size_t i, int vertex) {
        heap[i] = vertex;
        position[vertex] = i;
    }

public:
    explicit IndexedHeap(const Distances& distance)
        : distance(distance), position(distance.size(), absent) {}

    bool empty() const { return heap.empty(); }

    void push_or_decrease(int vertex) {
        auto i = position[vertex];
        if (i == absent) {
            i = heap.size();
            heap.push_back(vertex);
        }
        while (i > 0) {
            auto parent = (i - 1) / arity;
            if (distance[heap[parent]] <= distance[vertex]) break;
            place(i, heap[parent]);
            i = parent;
        }
        place(i, vertex);
    }

    int pop_min() {
        int vertex = heap.front();
        int tail = heap.back();
        heap.pop_back();
        position[vertex] = absent;
        if (heap.empty()) return vertex;

        std::size_t i = 0;
        while (i * arity + 1 < heap.size()) {
            auto first = i * arity + 1;
            auto end = std::min(first + arity, heap.size());
            auto best = first;
            for (auto child = first + 1; child < end; ++child) {
                if (distance[heap[child]] < distance[heap[best]]) best = child;
            }
            if (distance[tail] <= distance[heap[best]]) break;
            place(i, heap[best]);
            i = best;
        }
        place(i, tail);
        return vertex;
    }
};

void solve(const Graph& graph, Distances& distance) {
    IndexedHeap pending(distance);
    pending.push_or_decrease(0);
    while (!pending.empty()) {
        int u = pending.pop_min();
        for (auto [v, weight] : graph[u]) {
            Distance candidate = distance[u] + weight;
            if (candidate < distance[v]) {
                distance[v] = candidate;
                pending.push_or_decrease(v);
            }
        }
    }
}

int main() {
    return run_shortest_paths(solve);
}
