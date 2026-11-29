#include "common.hpp"

int main() {
    const auto data = read_input();
    constexpr unsigned block = 128;
    auto jump = data.next;
    std::vector<int> doubled(jump.size());
    for (unsigned span = 1; span < block; span *= 2) {
        for (std::size_t vertex = 0; vertex < jump.size(); ++vertex) {
            doubled[vertex] = jump[jump[vertex]];
        }
        jump.swap(doubled);
    }
    for (const auto query : data.queries) {
        int vertex = query.start;
        auto remaining = bounded_steps(data.next, query);
        while (remaining >= block) {
            vertex = jump[vertex];
            remaining -= block;
        }
        while (remaining > 0) {
            vertex = data.next[vertex];
            --remaining;
        }
        std::cout << vertex + 1 << '\n';
    }
}
