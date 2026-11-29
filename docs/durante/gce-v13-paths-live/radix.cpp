// Dijkstra with a monotone integer radix heap. Each bucket groups keys by
// their highest bit that differs from the last key removed.
#include "../gce-qualified-judge/corpus/generator.hpp"
#include <algorithm>
#include <array>
#include <bit>
#include <cstdint>
#include <iostream>
#include <limits>
#include <numeric>
#include <utility>
#include <vector>

using Key = std::uint32_t;
using Entry = std::pair<Key, int>;

class RadixHeap {
    std::array<std::vector<Entry>, 33> buckets;
    Key last = 0;
    std::size_t count = 0;
public:
    bool empty() const { return count == 0; }
    void push(Key key, int vertex) {
        buckets[std::bit_width(key ^ last)].emplace_back(key, vertex);
        ++count;
    }
    Entry pop() {
        if (buckets[0].empty()) {
            std::size_t i = 1;
            while (buckets[i].empty()) ++i;
            auto& source = buckets[i];
            last = std::min_element(source.begin(), source.end())->first;
            for (auto entry : source)
                buckets[std::bit_width(entry.first ^ last)].push_back(entry);
            source.clear();
        }
        Entry result = buckets[0].back();
        buckets[0].pop_back();
        --count;
        return result;
    }
};

int main() {
    int n, extra, max_cost;
    std::uint32_t seed;
    if (!(std::cin >> n >> extra >> max_cost >> seed) || n < 2 || extra < 0 || max_cost < 1) return 1;
    Generator rng(seed);
    std::vector<std::vector<Entry>> graph(n);
    for (int u = 0; u < n; ++u)
        graph[u].emplace_back(1 + rng.next() % max_cost, (u + 1) % n);
    for (int i = 0; i < extra; ++i) {
        int u = rng.next() % n;
        int v = (u + 1 + rng.next() % (n - 1)) % n;
        graph[u].emplace_back(1 + rng.next() % max_cost, v);
    }
    std::vector<Key> distance(n, std::numeric_limits<Key>::max());
    distance[0] = 0;
    RadixHeap pending;
    pending.push(0, 0);
    while (!pending.empty()) {
        auto [d, u] = pending.pop();
        if (d != distance[u]) continue;
        for (auto [weight, v] : graph[u]) {
            if (d + weight < distance[v]) {
                distance[v] = d + weight;
                pending.push(distance[v], v);
            }
        }
    }
    std::cout << std::accumulate(distance.begin(), distance.end(), std::uint64_t{0}) << '\n';
}
