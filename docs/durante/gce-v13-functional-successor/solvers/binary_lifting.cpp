#include "common.hpp"

#include <algorithm>
#include <bit>
#include <cstdint>
#include <iostream>
#include <utility>
#include <vector>

int main() {
    auto data = read_input();
    std::uint64_t largest = 0;
    for (const auto& query : data.queries) {
        largest = std::max(largest, query.steps);
    }

    std::vector<std::vector<int>> jump(std::bit_width(largest));
    if (!jump.empty()) {
        jump.front() = std::move(data.next);
    }
    for (std::size_t bit = 1; bit < jump.size(); ++bit) {
        const auto& half = jump[bit - 1];
        auto& full = jump[bit];
        full.resize(half.size());
        for (std::size_t vertex = 0; vertex < half.size(); ++vertex) {
            full[vertex] = half[half[vertex]];
        }
    }

    for (const auto& query : data.queries) {
        int vertex = query.start;
        auto steps = query.steps;
        while (steps != 0) {
            vertex = jump[std::countr_zero(steps)][vertex];
            steps &= steps - 1;
        }
        std::cout << vertex + 1 << '\n';
    }
}
